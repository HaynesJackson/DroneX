
import json
import os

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


# self-test
if __name__ == "__main__":
    grid = load_grid(GRID_PATH)
    cost_map = build_accessibility_map(grid["labels"]) # Label: terrain type of every cell

    impassable = 0
    for cost_row in cost_map:
        impassable += cost_row.count(None)
    print("Cost map:", len(cost_map), "x", len(cost_map[0]), "| impassable boxes:", impassable)

    print("Budget, adult, medium, clear, 3 min:", travel_budget("adult", "medium", "clear", 3))
    print("Budget, elderly, low, snow, 3 min:", travel_budget("elderly", "low", "snow", 3))