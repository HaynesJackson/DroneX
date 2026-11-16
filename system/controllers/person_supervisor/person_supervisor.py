from controller import Supervisor
import json

supervisor = Supervisor()
timestep = int(supervisor.getBasicTimeStep())
receiver = supervisor.getDevice("spawn receiver")
receiver.enable(timestep)
emitter = supervisor.getDevice("spawn emitter")
last_spawn_id = None

person = supervisor.getFromDef("MISSING_PERSON")
person_position = person.getField("translation")
person_height = person_position.getSFVec3f()[2]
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

while supervisor.step(timestep) != -1:
    while receiver.getQueueLength() > 0:
        request = json.loads(receiver.getString())
        receiver.nextPacket()

        # Repeated messages for the same mission must not move the person again
        if request["id"] != last_spawn_id:
            x, y = request["position"]
            ground_position.setSFVec3f([0, 0, ground_height(x, y)])
            person_position.setSFVec3f([x, y, person_height])
            last_spawn_id = request["id"]
            print("spawned person at", x, y)

        emitter.send(json.dumps({"id": request["id"]}).encode())
