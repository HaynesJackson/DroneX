"""S06 spike: drone uses lidar to find an obstacle.

Author: Shubham Belakone

The drone takes off and hovers in one spot.
The lidar looks in front of the drone and prints
how far away the closest thing is.
"""
from controller import Robot
import math

# Settings
WARNING_DISTANCE = 6.0   # warn if something is closer than this (meters)
HOVER_HEIGHT = 1.0       # how high the drone flies (meters)

robot = Robot()
timestep = int(robot.getBasicTimeStep())

# Turn on sensors
gps = robot.getDevice("gps")
imu = robot.getDevice("inertial unit")
gyro = robot.getDevice("gyro")
lidar = robot.getDevice("lidar")
gps.enable(timestep)
imu.enable(timestep)
gyro.enable(timestep)
lidar.enable(timestep)
lidar.enablePointCloud()  # lets us see the lidar dots in Webots

# Turn on motors
motors = [robot.getDevice("front left propeller"),
          robot.getDevice("front right propeller"),
          robot.getDevice("rear left propeller"),
          robot.getDevice("rear right propeller")]
for motor in motors:
    motor.setPosition(float("inf"))
    motor.setVelocity(1.0)

last_print = 0

while robot.step(timestep) != -1:
    x, y, z = gps.getValues()
    if math.isnan(x):
        continue  # GPS not ready yet

    roll, pitch, _ = imu.getRollPitchYaw()
    roll_speed, pitch_speed, _ = gyro.getValues()

    # Motor math to hover in one spot (from the Webots Mavic example)
    roll_input = 50 * max(-1, min(roll, 1)) + roll_speed
    pitch_input = 30 * max(-1, min(pitch, 1)) + pitch_speed
    lift = 3 * max(-1, min(HOVER_HEIGHT - z + 0.6, 1)) ** 3
    power = 68.5 + lift
    motors[0].setVelocity(power - roll_input + pitch_input)
    motors[1].setVelocity(-(power + roll_input + pitch_input))
    motors[2].setVelocity(-(power - roll_input - pitch_input))
    motors[3].setVelocity(power + roll_input - pitch_input)

    # Get all the lidar distances (one number per laser beam)
    distances = lidar.getRangeImage()

    # Look at every beam all around the drone
    front = distances

    # Remove "inf" values (that means the beam did not hit anything)
    hits = []
    for d in front:
        if not math.isinf(d):
            hits.append(d)

    # Print what the lidar sees once every second
    time_now = robot.getTime()
    if time_now - last_print >= 1:
        if len(hits) == 0:
            print("Path is clear")
        else:
            closest = round(min(hits), 2)
            if closest < WARNING_DISTANCE:
                print("Obstacle ahead:", closest, "m away")
            else:
                print("Something ahead at", closest, "m, still safe")
        last_print = time_now