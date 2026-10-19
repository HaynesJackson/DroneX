"""S47 spike: find spots the drone can't see.

Author: Shubham Belakone

Lidar points down. If a beam stops early, that spot is blocked.
Also times how long the check takes.
"""
from controller import Robot
import math
import time

# Settings
HOVER_HEIGHT = 3.0     # meters
CHECK_ON = True        # False = run without the check

robot = Robot()
timestep = int(robot.getBasicTimeStep())

# Sensors
gps = robot.getDevice("gps")
imu = robot.getDevice("inertial unit")
gyro = robot.getDevice("gyro")
lidar = robot.getDevice("lidar")
gps.enable(timestep)
imu.enable(timestep)
gyro.enable(timestep)
lidar.enable(timestep)

# Lidar grid size
cols = lidar.getHorizontalResolution()
rows = lidar.getNumberOfLayers()
side_angle = lidar.getFov()
front_angle = lidar.getVerticalFov()

# Motors
motors = [robot.getDevice("front left propeller"),
          robot.getDevice("front right propeller"),
          robot.getDevice("rear left propeller"),
          robot.getDevice("rear right propeller")]
for motor in motors:
    motor.setPosition(float("inf"))
    motor.setVelocity(1.0)

last_print = 0
total_time = 0
steps = 0

while robot.step(timestep) != -1:
    x, y, z = gps.getValues()
    if math.isnan(x):
        continue  # GPS not ready

    roll, pitch, _ = imu.getRollPitchYaw()
    roll_speed, pitch_speed, _ = gyro.getValues()

    # Hover (from Webots Mavic example)
    roll_input = 50 * max(-1, min(roll, 1)) + roll_speed
    pitch_input = 30 * max(-1, min(pitch, 1)) + pitch_speed
    lift = 3 * max(-1, min(HOVER_HEIGHT - z + 0.6, 1)) ** 3
    power = 68.5 + lift
    motors[0].setVelocity(power - roll_input + pitch_input)
    motors[1].setVelocity(-(power + roll_input + pitch_input))
    motors[2].setVelocity(-(power - roll_input - pitch_input))
    motors[3].setVelocity(power + roll_input - pitch_input)

    # Wait until high enough
    if z < HOVER_HEIGHT - 0.3:
        continue

    # Skip check if testing speed
    if not CHECK_ON:
        continue

    # Start timer
    start = time.perf_counter()

    distances = lidar.getRangeImage()

    # Check each beam
    grid = []
    blocked = 0
    for r in range(rows):
        line = ""
        angle1 = -front_angle / 2 + r * front_angle / (rows - 1)
        for c in range(cols):
            angle2 = -side_angle / 2 + c * side_angle / (cols - 1)

            # Expected vs actual distance
            should_be = z / (math.cos(angle1) * math.cos(angle2))
            actual = distances[r * cols + c]

            # Stopped early = blocked
            if actual < should_be * 0.8:
                line += "# "
                blocked += 1
            else:
                line += ". "
        grid.append(line)

    # Stop timer (ms)
    total_time += (time.perf_counter() - start) * 1000
    steps += 1

    # Print every 2 seconds
    time_now = robot.getTime()
    if time_now - last_print >= 2:
        print("Time:", round(time_now, 1), "s  Height:", round(z, 2), "m")
        for line in grid:
            print(line)
        print("Blocked spots:", blocked, "out of", rows * cols)
        print("Check time:", round(total_time / steps, 4), "ms per step")
        print()
        last_print = time_now