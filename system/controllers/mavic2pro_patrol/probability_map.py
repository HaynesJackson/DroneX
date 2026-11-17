# Accessibility map: cost of walking through each cell, based on terrain
# Dijkstra: cheapest total cost from the LKP to each cell -> reachable area (based on budget)
# Probability map: cheaper to reach -> more likely 

import json
import os
import math
import networkx as nx
from map_coordinates import get_map_coordinates

THIS_FOLDER = os.path.dirname(os.path.abspath(__file__))
GRID_PATH = os.path.join(THIS_FOLDER, "..", "map_supervisor", "terrain_grid.json")

# Label codes (must match map_supervisor.py)
GRASS = 0
FOREST = 1
WATER = 2
TRAIL = 3

# Walking cost per label
# Higher = slower to walk through. None = impassable
TERRAIN_COST = {
    TRAIL: 1.0,
    GRASS: 1.5,
    FOREST: 3.0,
    WATER: None,
}

# budget = walking speed (m per minute) × mobility × weather multiplier × elapsed minutes
# e.g. Walking 10 m of forest uses up 30 m of budget, because forest costs 3x.
# Keys below match the choices in mission_config.py.

# Base walking speed on trail by age group, meters per minute.
# "unknown" falls back to adult, since missing info is expected.
AGE_SPEED = {
    "adult": 70.0,
    "child": 50.0,
    "elderly": 40.0,
    "unknown": 70.0,
}

# How well they can move right now.
MOBILITY_FACTOR = {
    "high": 1.15,
    "medium": 1.0,
    "low": 0.6,
    "unknown": 1.0,
}

# Weather since disappearance slows the person down.
WEATHER_FACTOR = {
    "clear": 1.0,
    "rain": 0.8,
    "snow": 0.5,
}


def load_grid(path):
    """Read the terrain grid JSON written by map_supervisor"""
    with open(path) as grid_file:
        return json.load(grid_file)


def _is_valid_cell_waypoints(grid, waypoints, geographic=False):
    """Check that saved waypoints match the grid and their coordinate system."""
    if not isinstance(waypoints, list) or len(waypoints) != grid["num_rows"]:
        return False

    for row in waypoints:
        if not isinstance(row, list) or len(row) != grid["num_cols"]:
            return False
        for point in row:
            if (not isinstance(point, list) or len(point) != 2
                    or any(isinstance(value, bool)
                           or not isinstance(value, (int, float))
                           or not math.isfinite(value)
                           for value in point)):
                return False
            if geographic and not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180):
                return False
    return True


def ensure_cell_waypoints(grid, path=GRID_PATH):
    """Return local and WGS84 centers for every cell, persisting them once.

    The row/column layout matches labels and probabilities; row 0 is the
    southernmost row. Local points are [x, y] in webots meters; geographic
    points are [latitude, longitude], matching mapcoordinates and leaflet.
    """
    dirty = False
    local_waypoints = grid.get("cell_waypoints_local")

    # Migrate the first version of this feature, which saved local [x, y] points under the unqualified "cell_waypoints" key.
    if not _is_valid_cell_waypoints(grid, local_waypoints):
        local_waypoints = grid.get("cell_waypoints")
        if not _is_valid_cell_waypoints(grid, local_waypoints):
            origin_x = grid["origin_x"]
            origin_y = grid["origin_y"]
            size = grid["cell_size"]
            local_waypoints = [
                [
                    [origin_x + (col + 0.5) * size,
                     origin_y + (row + 0.5) * size]
                    for col in range(grid["num_cols"])
                ]
                for row in range(grid["num_rows"])
            ]
        dirty = True

    geographic_waypoints = grid.get("cell_waypoints_wgs84")
    if not _is_valid_cell_waypoints(grid, geographic_waypoints, geographic=True):
        coordinates = get_map_coordinates()
        geographic_waypoints = [
            [coordinates.to_latlon(*point) for point in row]
            for row in local_waypoints
        ]
        dirty = True

    if "cell_waypoints" in grid:
        grid.pop("cell_waypoints")
        dirty = True

    if dirty:
        # Persist once alongside the static terrain labels. Refreshes and later probability map builds reuse both coordinate representations.
        grid["cell_waypoints_local"] = local_waypoints
        grid["cell_waypoints_wgs84"] = geographic_waypoints
        temporary_path = path + ".tmp"
        with open(temporary_path, "w") as grid_file:
            json.dump(grid, grid_file)
        os.replace(temporary_path, path)

    return {
        "local": local_waypoints,
        "wgs84": geographic_waypoints,
    }

# Accessibility map: same 2D grid as labels, but each cell holds its walking cost (None = impassable)
# Label: terrain type of every cell
def build_accessibility_map(labels):
    """Turn each label into its walking cost. Same shape as labels"""
    cost_map = []
    for label_row in labels:
        cost_row = []
        for label in label_row:
            cost_row.append(TERRAIN_COST[label])
        cost_map.append(cost_row)
    return cost_map



# budget = walking speed (m per minute) × mobility × weather multiplier × elapsed minutes
# e.g. Walking 10 m of forest uses up 30 m of budget, because forest costs 3x.
# Keys below match the choices in mission_config.py.

def travel_budget(age_group, mobility, weather, elapsed_minutes):
    """How far the person could have walked, in trail meters."""
    if age_group not in AGE_SPEED:
        raise ValueError("Unknown age group: " + str(age_group))
    if mobility not in MOBILITY_FACTOR:
        raise ValueError("Unknown mobility: " + str(mobility))
    if weather not in WEATHER_FACTOR:
        raise ValueError("Unknown weather: " + str(weather))
    if elapsed_minutes < 0:
        raise ValueError("Elapsed time cannot be negative")

    speed = AGE_SPEED[age_group] * MOBILITY_FACTOR[mobility]
    factor = WEATHER_FACTOR[weather]
    return speed * factor * elapsed_minutes

def world_to_cell(grid, x, y):
    """ Given a world position, return row,col of world grid"""
    col = int((x - grid["origin_x"]) // grid["cell_size"])  # Origin is grid's corner, subtract to measure from the corner
    row = int((y - grid["origin_y"]) // grid["cell_size"]) 

    # Out of bounds
    if row < 0 or row >= grid["num_rows"]:
        return None
    if col < 0 or col >= grid["num_cols"]:
        return None
    return (row, col)


def build_graph(cost_map, cell_size):
    """One node per walkable cell; edges join up/down/left/right neighbors."""
    graph = nx.Graph()
    num_rows = len(cost_map)
    num_cols = len(cost_map[0])

    for row in range(num_rows):
        for col in range(num_cols):
            here = cost_map[row][col]
            if here is None:          # water: not a node at all
                continue
            graph.add_node((row, col))

            # Only link right and up, since left and down get linked from the other cell
            neighbors = [(row, col + 1), (row + 1, col)]
            for (n_row, n_col) in neighbors:
                if n_row >= num_rows or n_col >= num_cols:
                    continue
                there = cost_map[n_row][n_col]
                if there is None:
                    continue
                # Center-to-center walk is 10 m: 5 m in this cell's terrain + 5 m in the neighbor's
                # so cost = cell_size * average of the two costs
                step_cost = cell_size * (here + there) / 2
                graph.add_edge((row, col), (n_row, n_col), weight=step_cost)
    return graph


def reachable_area(grid, cost_map, lkp, budget):
    """Cheapest travel cost from the LKP to every cell within its budget.
    Returns a dict {(row, col): cost}."""
    start = world_to_cell(grid, lkp[0], lkp[1])
    if start is None:
        raise ValueError("Last known position is outside the map")
    if cost_map[start[0]][start[1]] is None:
        raise ValueError("Last known position is in water")

    graph = build_graph(cost_map, grid["cell_size"])
    return nx.single_source_dijkstra_path_length(graph, start, cutoff=budget)


def probability_map(grid, reachable, budget):
    """Turn reachable-area costs into probabilities that add up to 1.
    Returns a 2D grid (same shape as labels); unreachable cells are 0."""
    # Start with every cell at 0
    probabilities = []
    for row in range(grid["num_rows"]):
        probabilities.append([0.0] * grid["num_cols"])

    # Weight: cheaper to reach -> higher (LKP = 1, edge of budget ~ 0)
    total = 0.0
    for (row, col), cost in reachable.items():
        if budget == 0:
            weight = 1.0          # no time passed: person is at the LKP
        else:
            weight = 1 - cost / budget
        probabilities[row][col] = weight
        total += weight

    # Normalize so everything adds up to 1
    for row in range(grid["num_rows"]):
        for col in range(grid["num_cols"]):
            probabilities[row][col] = probabilities[row][col] / total

    return probabilities



def cells_for_drawing(grid, probabilities):
    """List of cells with probability > 0, each with lat/lon corners, ready for Leaflet UI."""
    cells = []
    size = grid["cell_size"]
    converter = get_map_coordinates()

    for row in range(grid["num_rows"]):
        for col in range(grid["num_cols"]):
            probability = probabilities[row][col]
            # skips the cell if its probability is 0
            if probability == 0:
                continue

            # cell corners in world meters
            west_x = grid["origin_x"] + col * size
            south_y = grid["origin_y"] + row * size
            east_x = west_x + size
            north_y = south_y + size

            # Keep all four corners so the UI cell lines up with the Webots cell.
            corners = converter.outline({
                "x_min": west_x, "x_max": east_x,
                "y_min": south_y, "y_max": north_y,
            })
            cells.append({
                "row": row,
                "col": col,
                "south": min(corner[0] for corner in corners),
                "west": min(corner[1] for corner in corners),
                "north": max(corner[0] for corner in corners),
                "east": max(corner[1] for corner in corners),
                "corners": corners,
                "probability": probability,
            })
    return cells


def build_from_mission(mission):
    """Run the full pipeline for a submitted mission. Returns the map plus grid info for drawing."""
    grid = load_grid(GRID_PATH)
    cost_map = build_accessibility_map(grid["labels"])

    person = mission["person"]
    budget = travel_budget(
        person["age_group"],
        person["mobility"],
        mission["weather"]["since_disappearance"],
        mission["minutes_since_seen"],
    )
    reachable = reachable_area(grid, cost_map, mission["last_known_position"], budget)
    probabilities = probability_map(grid, reachable, budget)
    cell_waypoints = ensure_cell_waypoints(grid)

    return {
        "origin_x": grid["origin_x"],
        "origin_y": grid["origin_y"],
        "cell_size": grid["cell_size"],
        "num_rows": grid["num_rows"],
        "num_cols": grid["num_cols"],
        "probabilities": probabilities,   # probabilities[row][col], row 0 = south
        "cell_waypoints": cell_waypoints["wgs84"], # [row][col] = [latitude, longitude]
        "cell_waypoints_local": cell_waypoints["local"], # [row][col] = [world_x, world_y]
    }


# self-test
if __name__ == "__main__":
    grid = load_grid(GRID_PATH)
    cost_map = build_accessibility_map(grid["labels"])

    # Budget: expected 70 * 1.0 * 1.0 * 3 = 210 
    #                  40 * 0.6 * 0.5 * 3 = 36
    adult_budget = travel_budget("adult", "medium", "clear", 3)
    elderly_budget = travel_budget("elderly", "low", "snow", 3)
    print("Adult budget:", adult_budget)
    print("Elderly budget:", elderly_budget)

    # LKP on the trail near the middle: expected cell (20, 21)
    lkp = [-5.2, -1.46]
    print("LKP cell:", world_to_cell(grid, lkp[0], lkp[1]))

    # Adult should reach more cells than elderly
    adult_area = reachable_area(grid, cost_map, lkp, adult_budget)
    elderly_area = reachable_area(grid, cost_map, lkp, elderly_budget)
    print("Adult reachable cells:", len(adult_area))
    print("Elderly reachable cells:", len(elderly_area))

    # LKP in water should be rejected
    try:
        reachable_area(grid, cost_map, [84.8, -191.46], 210)
    except ValueError as error:
        print("Water LKP:", error)

    # Probabilities should sum to 1, with the LKP cell the most likely
    adult_map = probability_map(grid, adult_area, adult_budget) # Builds prob map
    total = 0.0
    highest = 0.0
    for prob_row in adult_map:
        total += sum(prob_row)
        highest = max(highest, max(prob_row))
    print("Probability total:", round(total, 6))
    print("LKP cell probability:", adult_map[20][21], "| highest:", highest)
