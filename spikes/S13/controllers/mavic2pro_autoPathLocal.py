# Copyright 1996-2024 Cyberbotics Ltd.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

# Modified by Alessandra Blank, 10/11/26

"""
    Local-pathing spike controller with simple LiDAR obstacle avoidance.

    The drone flies toward a goal waypoint. If LiDAR point cloud data reports
    an obstacle in front of the drone, it inserts temporary detour waypoints,
    routes around the obstacle, and then returns to the original path.
"""

from controller import Robot
import math


def clamp(value, value_min, value_max):
    return min(max(value, value_min), value_max)


class Mavic (Robot):
    # Constants, empirically found.
    K_VERTICAL_THRUST = 68.5  # with this thrust, the drone lifts.
    # Vertical offset where the robot actually targets to stabilize itself.
    K_VERTICAL_OFFSET = 0.6
    K_VERTICAL_P = 3.0        # P constant of the vertical PID.
    K_ROLL_P = 50.0           # P constant of the roll PID.
    K_PITCH_P = 30.0          # P constant of the pitch PID.

    MAX_YAW_DISTURBANCE = 0.4
    MAX_PITCH_DISTURBANCE = -1

    # Local avoidance tuning.
    OBSTACLE_TRIGGER_DISTANCE = 2.0
    AVOID_LATERAL_OFFSET = 7.0
    AVOID_FORWARD_OFFSET = 7.0
    AVOID_CLEAR_DISTANCE = 1.8
    # Precision between the target position and the robot position in meters
    target_precision = 0.5

    def __init__(self):
        Robot.__init__(self)

        self.time_step = int(self.getBasicTimeStep())

        # Get and enable devices.
        self.camera = self.getDevice("camera")
        self.camera.enable(self.time_step)
        self.imu = self.getDevice("inertial unit")
        self.imu.enable(self.time_step)
        self.gps = self.getDevice("gps")
        self.gps.enable(self.time_step)
        self.gyro = self.getDevice("gyro")
        self.gyro.enable(self.time_step)
        self.lidar = self.getDevice("lidar")
        self.lidar.enable(self.time_step)
        self.lidar.enablePointCloud()

        self.front_left_motor = self.getDevice("front left propeller")
        self.front_right_motor = self.getDevice("front right propeller")
        self.rear_left_motor = self.getDevice("rear left propeller")
        self.rear_right_motor = self.getDevice("rear right propeller")
        self.camera_pitch_motor = self.getDevice("camera pitch")
        self.camera_pitch_motor.setPosition(0.7)
        motors = [self.front_left_motor, self.front_right_motor,
                  self.rear_left_motor, self.rear_right_motor]
        for motor in motors:
            motor.setPosition(float('inf'))
            motor.setVelocity(1)

        self.current_pose = 6 * [0]  # X, Y, Z, yaw, pitch, roll
        self.target_position = [0.0, 0.0, 0.0]
        self.target_altitude = 0

        self.route_waypoints = []
        self.route_index = 0
        self.avoidance_active = False
        self.resume_waypoint = [0.0, 0.0]
        self.avoidance_direction = 1
        self.path_start = None
        self.path_goal = [0.0, 0.0]
        self.goal_initialized = False
        self.avoidance_steps = []
        self.avoidance_step_index = 0
        self.obstacle_detection_armed = False
        self.obstacle_arm_distance = 2.0
        self.last_clear_time = -1000.0
        self.retrigger_cooldown = 1.5

    def set_position(self, pos):
        """
        Set the new absolute position of the robot
        Parameters:
            pos (list): [X,Y,Z,yaw,pitch,roll] current absolute position and angles
        """
        self.current_pose = pos

    def analyze_point_cloud(self):
        """Extract simple front-obstacle and side-clearance signals from LiDAR points."""
        points = self.lidar.getPointCloud()
        if points is None:
            return float("inf"), float("inf"), float("inf")

        front_min = float("inf")
        left_min = float("inf")
        right_min = float("inf")

        for point in points:
            x_value = point.x
            y_value = point.y
            z_value = point.z

            # Ignore very high and very low points to focus on near-flight obstacles.
            if z_value < -2.0 or z_value > 2.0:
                continue

            distance = math.sqrt(x_value * x_value + y_value * y_value + z_value * z_value)

            # Narrow frontal cone used to trigger avoidance.
            if x_value > 0.2 and abs(y_value) < 1.8 and distance < front_min:
                front_min = distance

            # Coarse left/right clearance for selecting detour direction.
            if y_value > 0.2 and distance < left_min:
                left_min = distance
            elif y_value < -0.2 and distance < right_min:
                right_min = distance

        return front_min, left_min, right_min

    def normalize_angle(self, angle):
        return (angle + math.pi) % (2 * math.pi) - math.pi

    def control_to_heading(self, desired_yaw):
        """Generate yaw control for a desired heading and hover in place."""
        angle_left = self.normalize_angle(desired_yaw - self.current_pose[5])
        if abs(angle_left) < 0.12:
            return 0.0, 0.0, True

        yaw_disturbance = self.MAX_YAW_DISTURBANCE * angle_left / (2 * math.pi)
        return yaw_disturbance, 0.0, False

    def control_to_point(self, target_x, target_y):
        """Generate yaw/pitch control toward an absolute target point."""
        self.target_position[0] = float(target_x)
        self.target_position[1] = float(target_y)

        target_heading = math.atan2(
            self.target_position[1] - self.current_pose[1], self.target_position[0] - self.current_pose[0])
        angle_left = self.normalize_angle(target_heading - self.current_pose[5])

        distance_left = math.sqrt(((self.target_position[0] - self.current_pose[0]) ** 2) +
                                   ((self.target_position[1] - self.current_pose[1]) ** 2))
        if distance_left < self.target_precision:
            return 0.0, 0.0, True

        yaw_disturbance = self.MAX_YAW_DISTURBANCE * angle_left / (2 * math.pi)
        angle_magnitude = max(abs(angle_left), 1e-3)
        pitch_disturbance = clamp(
            math.log10(angle_magnitude), self.MAX_PITCH_DISTURBANCE, 0.1)
        return yaw_disturbance, pitch_disturbance, False

    def start_avoidance_sequence(self, original_target):
        """Build the requested right-turn / forward / left-check sequence."""
        current_yaw = self.current_pose[5]
        right_yaw = self.normalize_angle(current_yaw - math.pi / 2)
        original_yaw = self.normalize_angle(current_yaw)
        left_yaw = self.normalize_angle(current_yaw + math.pi / 2)

        self.avoidance_steps = [
            {"action": "turn", "yaw": right_yaw},
            {"action": "move", "yaw": right_yaw, "distance": 1.0, "target": None},
            {"action": "turn", "yaw": original_yaw},
            {"action": "check"},
            {"action": "move", "yaw": original_yaw, "distance": 1.0, "target": None},
            {"action": "turn", "yaw": left_yaw},
            {"action": "check"},
            {"action": "move", "yaw": left_yaw, "distance": 1.0, "target": None},
            {"action": "turn", "yaw": original_yaw},
        ]
        self.avoidance_step_index = 0
        self.avoidance_active = True
        self.resume_waypoint = [float(original_target[0]), float(original_target[1])]
        print("Obstacle detected: starting right detour")

    def advance_avoidance_step(self):
        self.avoidance_step_index += 1
        if self.avoidance_step_index >= len(self.avoidance_steps):
            self.avoidance_active = False
            self.route_waypoints = [self.resume_waypoint]
            self.route_index = 0
            self.target_position[0] = float(self.resume_waypoint[0])
            self.target_position[1] = float(self.resume_waypoint[1])
            self.last_clear_time = self.getTime()
            print("Obstacle cleared: rejoining original path")

    def update_avoidance(self, front_distance):
        if self.avoidance_step_index >= len(self.avoidance_steps):
            self.avoidance_active = False
            return 0.0, 0.0

        step = self.avoidance_steps[self.avoidance_step_index]
        action = step["action"]

        if action == "turn":
            yaw_disturbance, pitch_disturbance, done = self.control_to_heading(step["yaw"])
            if done:
                self.advance_avoidance_step()
            return yaw_disturbance, pitch_disturbance

        if action == "check":
            if front_distance > self.AVOID_CLEAR_DISTANCE:
                self.advance_avoidance_step()
            return 0.0, 0.0

        if action == "move":
            if step["target"] is None:
                x_pos = self.current_pose[0]
                y_pos = self.current_pose[1]
                step["target"] = [
                    x_pos + math.cos(step["yaw"]) * step["distance"],
                    y_pos + math.sin(step["yaw"]) * step["distance"],
                ]

            yaw_disturbance, pitch_disturbance, done = self.control_to_point(
                step["target"][0], step["target"][1])
            if done:
                self.advance_avoidance_step()
            return yaw_disturbance, pitch_disturbance

        return 0.0, 0.0

    def insert_avoidance_route(self, original_target, left_clearance, right_clearance):
        """Start the deterministic local avoidance sequence."""
        self.start_avoidance_sequence(original_target)

    def build_rejoin_route(self):
        """Build waypoints that return to the original path line, then continue to goal."""
        if self.resume_waypoint is not None:
            resume_target = [float(self.resume_waypoint[0]), float(self.resume_waypoint[1])]
        elif self.path_goal is not None:
            resume_target = [float(self.path_goal[0]), float(self.path_goal[1])]
        else:
            resume_target = [float(self.current_pose[0]), float(self.current_pose[1])]

        if self.path_start is None or self.path_goal is None:
            return [resume_target]

        x_pos = self.current_pose[0]
        y_pos = self.current_pose[1]

        path_dx = self.path_goal[0] - self.path_start[0]
        path_dy = self.path_goal[1] - self.path_start[1]
        path_length_sq = path_dx * path_dx + path_dy * path_dy

        if path_length_sq < 1e-6:
            return [resume_target]

        # Projection of current position onto the original start->goal path.
        t_value = ((x_pos - self.path_start[0]) * path_dx + (y_pos - self.path_start[1]) * path_dy) / path_length_sq
        t_value = clamp(t_value, 0.0, 1.0)
        rejoin_point = [
            self.path_start[0] + t_value * path_dx,
            self.path_start[1] + t_value * path_dy
        ]

        rejoin_distance = math.sqrt((rejoin_point[0] - x_pos) ** 2 + (rejoin_point[1] - y_pos) ** 2)
        if rejoin_distance < self.target_precision:
            return [resume_target]
        return [rejoin_point, resume_target]

    def move_to_target(self, verbose_movement=False, verbose_target=False):
        """
        Move the robot to the given coordinates
        Parameters:
            verbose_movement (bool): whether to print remaning angle and distance or not
            verbose_target (bool): whether to print targets or not
        Returns:
            yaw_disturbance (float): yaw disturbance (negative value to go on the right)
            pitch_disturbance (float): pitch disturbance (negative value to go forward)
        """

        if self.target_position[0:2] == [0, 0]:  # Initialization
            self.target_position[0] = float(self.route_waypoints[0][0])
            self.target_position[1] = float(self.route_waypoints[0][1])
            if verbose_target:
                print("First target: ", self.target_position[0:2])

        # if the robot is at the position with a precision of target_precision
        if all([abs(x1 - x2) < self.target_precision for (x1, x2) in zip(self.target_position, self.current_pose[0:2])]):

            self.route_index += 1
            if self.route_index > len(self.route_waypoints) - 1:
                # Hold last waypoint after completion.
                self.route_index = len(self.route_waypoints) - 1
            self.target_position[0] = float(self.route_waypoints[self.route_index][0])
            self.target_position[1] = float(self.route_waypoints[self.route_index][1])
            if verbose_target:
                print("Target reached! New target: ",
                      self.target_position[0:2])

        distance_to_target = math.sqrt(
            (self.target_position[0] - self.current_pose[0]) ** 2 +
            (self.target_position[1] - self.current_pose[1]) ** 2
        )

        # If we are effectively at the final target, hover in place instead of rotating on noise.
        if self.route_index == len(self.route_waypoints) - 1 and distance_to_target < self.target_precision:
            return 0.0, 0.0

        # This will be in ]-pi;pi]
        self.target_position[2] = math.atan2(
            self.target_position[1] - self.current_pose[1], self.target_position[0] - self.current_pose[0])
        # This is now in ]-2pi;2pi[
        angle_left = self.target_position[2] - self.current_pose[5]
        # Normalize turn angle to ]-pi;pi]
        angle_left = (angle_left + 2 * math.pi) % (2 * math.pi)
        if (angle_left > math.pi):
            angle_left -= 2 * math.pi

        # Turn the robot to the left or to the right according the value and the sign of angle_left
        yaw_disturbance = self.MAX_YAW_DISTURBANCE * angle_left / (2 * math.pi)
        # non proportional and decreasing function
        angle_magnitude = max(abs(angle_left), 1e-3)
        pitch_disturbance = clamp(
            math.log10(angle_magnitude), self.MAX_PITCH_DISTURBANCE, 0.1)

        if verbose_movement:
            distance_left = math.sqrt(((self.target_position[0] - self.current_pose[0]) ** 2) + (
                (self.target_position[1] - self.current_pose[1]) ** 2))
            print("remaning angle: {:.4f}, remaning distance: {:.4f}".format(
                angle_left, distance_left))
        return yaw_disturbance, pitch_disturbance

    def run(self):
        t1 = self.getTime()

        roll_disturbance = 0
        pitch_disturbance = 0
        yaw_disturbance = 0

        # Goal is initialized from the drone's starting pose and heading.
        self.route_waypoints = [[0.0, 0.0]]
        self.route_index = 0
        self.path_goal = self.route_waypoints[0]
        # target altitude of the robot in meters
        self.target_altitude = 2

        while self.step(self.time_step) != -1:

            # Read sensors
            roll, pitch, yaw = self.imu.getRollPitchYaw()
            x_pos, y_pos, altitude = self.gps.getValues()
            roll_acceleration, pitch_acceleration, _ = self.gyro.getValues()
            self.set_position([x_pos, y_pos, altitude, roll, pitch, yaw])

            if self.path_start is None:
                self.path_start = [x_pos, y_pos]

            distance_from_start = math.sqrt(
                (x_pos - self.path_start[0]) ** 2 + (y_pos - self.path_start[1]) ** 2
            )
            if altitude > self.target_altitude - 0.2 and distance_from_start > self.obstacle_arm_distance:
                self.obstacle_detection_armed = True

            if not self.goal_initialized:
                self.path_goal = [
                    x_pos + math.cos(yaw) * 30.0,
                    y_pos + math.sin(yaw) * 30.0
                ]
                self.route_waypoints = [self.path_goal]
                self.route_index = 0
                self.target_position[0] = float(self.path_goal[0])
                self.target_position[1] = float(self.path_goal[1])
                self.goal_initialized = True
                print(f"Goal initialized 30m ahead at ({self.path_goal[0]:.2f}, {self.path_goal[1]:.2f})")

            if altitude > self.target_altitude - 1:
                front_distance, left_clearance, right_clearance = self.analyze_point_cloud()

                can_retrigger = self.getTime() - self.last_clear_time > self.retrigger_cooldown

                if self.obstacle_detection_armed and (not self.avoidance_active) and can_retrigger and front_distance < self.OBSTACLE_TRIGGER_DISTANCE:
                    # Insert temporary local-waypoint detour around the obstacle.
                    current_target = self.route_waypoints[self.route_index]
                    self.insert_avoidance_route(current_target, left_clearance, right_clearance)

                if self.avoidance_active:
                    yaw_disturbance, pitch_disturbance = self.update_avoidance(front_distance)
                elif self.getTime() - t1 > 0.1:
                    # as soon as it reach the target altitude, compute the disturbances to go to the given waypoints.
                    yaw_disturbance, pitch_disturbance = self.move_to_target()
                    t1 = self.getTime()

            roll_input = self.K_ROLL_P * clamp(roll, -1, 1) + roll_acceleration + roll_disturbance
            pitch_input = self.K_PITCH_P * clamp(pitch, -1, 1) + pitch_acceleration + pitch_disturbance
            yaw_input = yaw_disturbance
            clamped_difference_altitude = clamp(self.target_altitude - altitude + self.K_VERTICAL_OFFSET, -1, 1)
            vertical_input = self.K_VERTICAL_P * pow(clamped_difference_altitude, 3.0)

            front_left_motor_input = self.K_VERTICAL_THRUST + vertical_input - yaw_input + pitch_input - roll_input
            front_right_motor_input = self.K_VERTICAL_THRUST + vertical_input + yaw_input + pitch_input + roll_input
            rear_left_motor_input = self.K_VERTICAL_THRUST + vertical_input + yaw_input - pitch_input - roll_input
            rear_right_motor_input = self.K_VERTICAL_THRUST + vertical_input - yaw_input - pitch_input + roll_input

            self.front_left_motor.setVelocity(front_left_motor_input)
            self.front_right_motor.setVelocity(-front_right_motor_input)
            self.rear_left_motor.setVelocity(-rear_left_motor_input)
            self.rear_right_motor.setVelocity(rear_right_motor_input)


# To use this controller, the basicTimeStep should be set to 8 and the defaultDamping
# with a linear and angular damping both of 0.5
robot = Mavic()
robot.run()
