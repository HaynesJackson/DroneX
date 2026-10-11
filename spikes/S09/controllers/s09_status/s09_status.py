"""S09 spike: drone reports its own status using GPS.


Author: Shubham Belakone

The drone takes off, flies forward 5 meters, then hovers.
It prints its status and saves data to a CSV file.
"""
from controller import Robot
import csv
import math

# Settings
GOAL_DISTANCE = 5.0    # meters to fly forward
HOVER_HEIGHT = 1.0     # meters
MOVING_SPEED = 0.2     # above this speed, the drone is moving

robot = Robot()
timestep = int(robot.getBasicTimeStep())

# Turn on sensors
gps = robot.getDevice("gps")
imu = robot.getDevice("inertial unit")
gyro = robot.getDevice("gyro")
gps.enable(timestep)
imu.enable(timestep)
gyro.enable(timestep)


# Turn on motors
motors = [robot.getDevice("front left propeller"),
          robot.getDevice("front right propeller"),
          robot.getDevice("rear left propeller"),
          robot.getDevice("rear right propeller")]
for motor in motors:
    motor.setPosition(float("inf"))
    motor.setVelocity(1.0)


# CSV file to save the results
file = open("mission_log.csv", "w", newline="")
writer = csv.writer(file)
writer.writerow(["time", "x", "y", "z", "speed", "distance", "status"])



start = None
last_position = None
last_status = ""
last_save = 0

while robot.step(timestep) != -1:
    x, y, z = gps.getValues()
    if math.isnan(x):
        continue  # GPS not ready yet
    if start is None:
        start = (x, y)
        

    roll, pitch, _ = imu.getRollPitchYaw()
    roll_speed, pitch_speed, _ = gyro.getValues()

    # How far the drone has gone and how fast it is moving
    distance = math.dist((x, y), start)
    if last_position is None:
        speed = 0
    else:
        speed = math.dist((x, y, z), last_position) / (timestep / 1000)
    last_position = (x, y, z)



    # Decide the status
    if distance >= GOAL_DISTANCE:
        status = "REACHED"
    elif speed > MOVING_SPEED:
        status = "MOVING"
    else:
        status = "IDLE"


    # Lean forward to fly, stop leaning once the goal is reached
    if status != "REACHED" and z > HOVER_HEIGHT - 0.2:
        forward = -2.0
    else:
        forward = 0.0

    # Motor math to keep the drone stable (from the Webots Mavic example)
    roll_input = 50 * max(-1, min(roll, 1)) + roll_speed
    pitch_input = 30 * max(-1, min(pitch, 1)) + pitch_speed + forward
    lift = 3 * max(-1, min(HOVER_HEIGHT - z + 0.6, 1)) ** 3
    power = 68.5 + lift
    motors[0].setVelocity(power - roll_input + pitch_input)
    motors[1].setVelocity(-(power + roll_input + pitch_input))
    motors[2].setVelocity(-(power - roll_input - pitch_input))
    motors[3].setVelocity(power + roll_input - pitch_input)



    # Tell the operator when the status changes
    time_now = robot.getTime()
    if status != last_status:
        print(f"[{time_now:.1f}s] Drone is {status} at ({x:.2f}, {y:.2f}, {z:.2f})")
        last_status = status


    # Save one row every second
    if time_now - last_save >= 1:
        writer.writerow([round(time_now, 1), round(x, 2), round(y, 2), round(z, 2),
                         round(speed, 2), round(distance, 2), status])
        file.flush()
        last_save = time_now