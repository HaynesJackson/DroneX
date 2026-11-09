from controller import Supervisor
import random
import math

SEED = 67
RADIUS = 3.0
AREA_MIN = -10.0
AREA_MAX = 10.0


def make_circle(center_x, center_y):
    points = []
    for i in range(8):
        angle = 2 * math.pi * i / 8
        x = center_x + RADIUS * math.cos(angle)
        y = center_y + RADIUS * math.sin(angle)
        points.append(f"{x:.1f} {y:.1f}")
    return ", ".join(points)
    

supervisor = Supervisor()
timestep = int(supervisor.getBasicTimeStep())

person = supervisor.getFromDef("MISSING_PERSON")
person_position = person.getField("translation")
ground_position = supervisor.getFromDef("PERSON_GROUND").getField("translation")

# Load the terrain heights once.
origin = supervisor.getFromDef("FLOOR").getPosition()
grid = supervisor.getFromDef("FLOOR_SHAPE").getField("geometry").getSFNode()
x_points = grid.getField("xDimension").getSFInt32()
y_points = grid.getField("yDimension").getSFInt32()
x_spacing = grid.getField("xSpacing").getSFFloat()
y_spacing = grid.getField("ySpacing").getSFFloat()
height_field = grid.getField("height")
heights = []
for i in range(x_points * y_points):
    heights.append(height_field.getMFFloat(i))


def ground_height(x, y):
    grid_x = (x - origin[0]) / x_spacing
    grid_y = (y - origin[1]) / y_spacing
    column = min(int(grid_x), x_points - 2)
    row = min(int(grid_y), y_points - 2)
    x_fraction = grid_x - column
    y_fraction = grid_y - row

    index = row * x_points + column
    bottom_left = heights[index]
    bottom_right = heights[index + 1]
    top_left = heights[index + x_points]
    top_right = heights[index + x_points + 1]

    # Each cell is split diagonally into two triangles.
    if y_fraction <= x_fraction:
        return (origin[2] + bottom_left
                + x_fraction * (bottom_right - bottom_left)
                + y_fraction * (top_right - bottom_right))
    return (origin[2] + bottom_left
            + x_fraction * (top_right - top_left)
            + y_fraction * (top_left - bottom_left))


person_x, person_y, _ = person_position.getSFVec3f()
ground_position.setSFVec3f([0, 0, ground_height(person_x, person_y)])

random.seed(SEED)
x = random.uniform(AREA_MIN, AREA_MAX)
y = random.uniform(AREA_MIN, AREA_MAX)

trajectory = make_circle(x, y) # Create person path waypoints

args = person.getField("controllerArgs") #Set controllerArgs --trajectory to waypoints
args.setMFString(0, "--trajectory=" + trajectory)

# controllerArgs are read only at process launch, so restart the
# pedestrian controller to make it pick up the new trajectory.
person.restartController() 


print("spawned person at", x, y)


while supervisor.step(timestep) != -1:
    person_x, person_y, _ = person_position.getSFVec3f()
    ground_position.setSFVec3f([0, 0, ground_height(person_x, person_y)])
