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
    pass
  