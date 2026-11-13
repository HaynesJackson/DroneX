from controller import Supervisor
from shapely.geometry import Point, Polygon, LineString, box
import json
import time
from pathlib import Path

supervisor = Supervisor()
timestep = int(supervisor.getBasicTimeStep())


def find_elevation_grid(node):
    """Searches for ElevationGrid under Floor node"""
    children = node.getField("children")
    for i in range(children.getCount()):
        child = children.getMFNode(i)
        if child.getTypeName() == "Shape":
            geometry = child.getField("geometry").getSFNode()
            if geometry is not None and geometry.getTypeName() == "ElevationGrid":
                return geometry
    return None


# Find the terrain node and fail loudly if it's missing or renamed
floor = supervisor.getFromDef("FLOOR")
if floor is None:
    raise RuntimeError("map_supervisor: no node with DEF FLOOR in the world")

grid = find_elevation_grid(floor)
if grid is None:
    raise RuntimeError("map_supervisor: FLOOR has no ElevationGrid inside it")

# Read the terrain's position and size
floor_position = floor.getField("translation").getSFVec3f() # Terrains corners
x_count = grid.getField("xDimension").getSFInt32() # number of height points along x
y_count = grid.getField("yDimension").getSFInt32()
x_spacing = grid.getField("xSpacing").getSFFloat() # meters between points
y_spacing = grid.getField("ySpacing").getSFFloat()

# Size in meters
width_m = (x_count - 1) * x_spacing # (count - 1) * spacing since N posts have N - 1 gaps
height_m = (y_count - 1) * y_spacing

print("FLOOR translation:", floor_position)
print("Terrain size (m):", round(width_m, 1), "x", round(height_m, 1))

CELL_SIZE = 10.0
GRASS = 0
FOREST = 1
WATER = 2
TRAIL = 3

num_cols = int(width_m // CELL_SIZE) # Number of cells in our grid 
num_rows = int(height_m // CELL_SIZE)

def cell_center(row, col):
    """World (x, y) of the middle of a cell."""
    x = floor_position[0] + (col + 0.5) * CELL_SIZE
    y = floor_position[1] + (row + 0.5) * CELL_SIZE
    return x, y
    
def find_forest_polygon():
    """Turns Forest.shape into py list of (x,y)."""
    root_children = supervisor.getRoot().getField("children")
    for i in range(root_children.getCount()):
        node = root_children.getMFNode(i)
        if node.getTypeName() == "Forest":
            shape_field = node.getField("shape") # Boundary for the forest area
            points = []
            for j in range(shape_field.getCount()):
                points.append(shape_field.getMFVec2f(j))
            return points
    print("map_supervisor: no Forest node found, skipping forest labels")
    return None

    
labels = [] # Our grid: abstraction derived from xy / cell size
for row in range(num_rows):
    one_row = []
    for col in range(num_cols):
        one_row.append(GRASS)
    labels.append(one_row)
    
   
# Mark cell whose center is inside the forest outline
forest_points = find_forest_polygon()
if forest_points is not None:
    forest_shape = Polygon(forest_points)
    print("Forest valid:", forest_shape.is_valid)

    for row in range(num_rows):
        for col in range(num_cols):
            x, y = cell_center(row, col)
            if forest_shape.contains(Point(x, y)): # Checks if center point is forest
                labels[row][col] = FOREST



""" WATER """
def find_water_polygons():
    """Return a list of outlines (one per water node), in world meters."""
    polygons = [] # One outline per water body; each outline is a list of [x, y] points
    root_children = supervisor.getRoot().getField("children")
    for i in range(root_children.getCount()):
        node = root_children.getMFNode(i)
        # Iterate through children node and find water node
        if node.getDef() == "water" and node.getTypeName() in ("Pose", "Transform"):
            offset = node.getField("translation").getSFVec3f()   # water's point location
            shape = node.getField("children").getMFNode(0)       # Shape of water
            face_set = shape.getField("geometry").getSFNode()    # 3D surface of water
            point_field = face_set.getField("coord").getSFNode().getField("point") # List of points to create the shape

            outline = [] # Stores water bodies shapeS cords 
            for j in range(point_field.getCount()):
                local = point_field.getMFVec3f(j)                # [x, y, z] relative to offsett/pin translation
                outline.append([offset[0] + local[0], offset[1] + local[1]])  # adjusted to world x, y; drop z
            polygons.append(outline)

    if len(polygons) == 0:
        print("map_supervisor: no water nodes found, skipping water labels")
    return polygons


# Mark cell whose center is inside the water outline
water_outlines = find_water_polygons()

for outline in water_outlines:
    water_shape = Polygon(outline) # Constructs the water poly 
    print("Water area (m^2):", round(water_shape.area))
    for row in range(num_rows):    # and check if a cell center is inside this water poly 
        for col in range(num_cols):
            x, y = cell_center(row, col)
            if water_shape.contains(Point(x, y)):
                labels[row][col] = WATER


def find_trail_line():
    """Return the trail's center path as a list of [x, y] points in world meters."""
    trail = supervisor.getFromDef("May_Lake_Trail")
    if trail is None:
        print("map_supervisor: no node with DEF May_Lake_Trail, skipping trail labels")
        return None

    face_set = trail.getField("geometry").getSFNode()        # geometry 
    coord_node = face_set.getField("coord").getSFNode()      # coordinate
    point_field = coord_node.getField("point")               # point list for the shape of the path

    center_path = [] # Stores a center path placed at the midpoint of left and right bounds
    
    # Calculates the midpoint path
    for j in range(0, point_field.getCount(), 2):
        left = point_field.getMFVec3f(j)
        right = point_field.getMFVec3f(j + 1)
        middle_x = (left[0] + right[0]) / 2   # midpoint of x
        middle_y = (left[1] + right[1]) / 2   # midpoint of y
        center_path.append([middle_x, middle_y])
    return center_path


# Mark cells the trail passes through. 
trail_points = find_trail_line()
if trail_points is not None:
    trail_line = LineString(trail_points) # Construct a line, similar to Polygon constructor
    half = CELL_SIZE / 2

    # For each cell, build a box around the center and check if trail exist in the box
    for row in range(num_rows):
        for col in range(num_cols):
            x, y = cell_center(row, col)
            cell_square = box(x - half, y - half, x + half, y + half)  # the whole 10 m box
            if trail_line.intersects(cell_square):
                labels[row][col] = TRAIL


forest_count = 0
for one_row in labels:
    forest_count += one_row.count(FOREST)
print("Grid:", num_cols, "x", num_rows, "| forest boxes:", forest_count)

water_count = 0
for one_row in labels:
    water_count += one_row.count(WATER)
print("Water boxes:", water_count)

trail_count = 0
for one_row in labels:
    trail_count += one_row.count(TRAIL)
print("Trail boxes:", trail_count)



# Save the grid for drone to load it
controller_folder = Path(__file__).resolve().parent
map_reference = None
world_children = supervisor.getRoot().getField("children")
for child_index in range(world_children.getCount()):
    world_node = world_children.getMFNode(child_index)
    if world_node.getTypeName() == "WorldInfo":
        # Read the same reference that the drone's GPS is using.
        latitude, longitude, altitude = world_node.getField("gpsReference").getSFVec3f()
        gps_coordinate_system = world_node.getField("gpsCoordinateSystem").getSFString()
        world_axes = world_node.getField("coordinateSystem").getSFString()
        utm_zone = min(60, int((longitude + 180) // 6) + 1)
        projection_code = (32600 if latitude >= 0 else 32700) + utm_zone
        map_reference = {
            "crs": f"EPSG:{projection_code}",
            "world_origin_latitude": latitude,
            "world_origin_longitude": longitude,
            "world_origin_altitude": altitude,
            "gps_coordinate_system": gps_coordinate_system,
            "world_axes": world_axes,
        }
        break

grid_data = {
    "origin_x": floor_position[0],   # terrain corner in world meters
    "origin_y": floor_position[1],
    "cell_size": CELL_SIZE,
    "num_rows": num_rows,
    "num_cols": num_cols,
    "labels": labels,                # labels[row][col]: 0 grass, 1 forest, 2 water, 3 trail
    "created_at": time.time(),       # when this file was written (seconds)
    "map_reference": map_reference,
    "terrain_bounds": {
        "x_min": floor_position[0],
        "x_max": floor_position[0] + width_m,
        "y_min": floor_position[1],
        "y_max": floor_position[1] + height_m,
    },
    "search_bounds": {
        "x_min": floor_position[0],
        "x_max": floor_position[0] + num_cols * CELL_SIZE,
        "y_min": floor_position[1],
        "y_max": floor_position[1] + num_rows * CELL_SIZE,
    },
}

# Write beside this controller so both controllers find the same file.
grid_path = controller_folder / "terrain_grid.json"
temporary_grid_path = controller_folder / "terrain_grid.tmp"
with temporary_grid_path.open("w", encoding="utf-8") as grid_file:
    json.dump(grid_data, grid_file)
temporary_grid_path.replace(grid_path)
print("Saved terrain_grid.json")


# Keep the controller alive so webots doesn't complain
while supervisor.step(timestep) != -1:

    pass
