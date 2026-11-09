from controller import Supervisor

supervisor = Supervisor()
timestep = int(supervisor.getBasicTimeStep())


def find_elevation_grid(node):
    """Search a node's children for a Shape whose geometry is an ElevationGrid."""
    children = node.getField("children")
    for i in range(children.getCount()):
        child = children.getMFNode(i)
        if child.getTypeName() == "Shape":
            geometry = child.getField("geometry").getSFNode()
            if geometry is not None and geometry.getTypeName() == "ElevationGrid":
                return geometry
    return None


# Find the terrain node. Fail loudly if it's missing or renamed.
floor = supervisor.getFromDef("FLOOR")
if floor is None:
    raise RuntimeError("map_supervisor: no node with DEF FLOOR in the world")

grid = find_elevation_grid(floor)
if grid is None:
    raise RuntimeError("map_supervisor: FLOOR has no ElevationGrid inside it")

# Read the terrain's position and size.
floor_position = floor.getField("translation").getSFVec3f()
x_count = grid.getField("xDimension").getSFInt32()
y_count = grid.getField("yDimension").getSFInt32()
x_spacing = grid.getField("xSpacing").getSFFloat()
y_spacing = grid.getField("ySpacing").getSFFloat()

# Size in meters: (points - 1) gaps between grid points.
width_m = (x_count - 1) * x_spacing
height_m = (y_count - 1) * y_spacing

print("FLOOR translation:", floor_position)
print("Terrain size (m):", round(width_m, 1), "x", round(height_m, 1))

# Keep the controller alive so Webots doesn't complain.
while supervisor.step(timestep) != -1:
    pass