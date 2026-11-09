from controller import Supervisor
from shapely.geometry import Point, Polygon  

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
    raise RuntimeError("map_supervisor: no Forest node in the world")

    
labels = [] # Our grid: abstraction derived from xy / cell size
for row in range(num_rows):
    one_row = []
    for col in range(num_cols):
        one_row.append(GRASS)
    labels.append(one_row)
    
   
# Mark boxes whose center is inside the forest outline
forest_shape = Polygon(find_forest_polygon())
print("Forest valid:", forest_shape.is_valid)
 
for row in range(num_rows):
    for col in range(num_cols):
        x, y = cell_center(row, col)
        if forest_shape.contains(Point(x, y)): # Checks if center point is forest 
            labels[row][col] = FOREST

forest_count = 0
for one_row in labels:
    forest_count += one_row.count(FOREST)
print("Grid:", num_cols, "x", num_rows, "| forest boxes:", forest_count)


# Keep the controller alive so webots doesn't complain
while supervisor.step(timestep) != -1:
    if forest_shape.contains(Point(x, y)):
        labels[row][col] = FOREST
    
    pass
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    