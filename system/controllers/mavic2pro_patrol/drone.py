from controller import Robot
from mission_config import MissionConfig
from mission_start import MissionStart
from drone_characteristics import limit_forward_pitch, apply_camera_fov

from drone_state import DroneState, MissionState # Drone state PR4
from obstacle_avoidance import ObstacleAvoider
from person_detection import PersonDetector
from tasks import ReturnHomeTask
import commands

import numpy as np

from util import clamp
from coverage_grid import CoverageGrid
from battery import Battery
from mission_log import MissionLog
from map_coordinates import get_map_coordinates
from pyproj.exceptions import ProjError


class Mavic(Robot):
    # Constants, empirically found.
    K_VERTICAL_THRUST = 68.5  # with this thrust, the drone lifts.
    # Vertical offset where the robot actually targets to stabilize itself.
    K_VERTICAL_OFFSET = 0.6
    K_VERTICAL_P = 3.0        # P constant of the vertical PID.
    K_ROLL_P = 50.0           # P constant of the roll PID.
    K_PITCH_P = 30.0          # P constant of the pitch PID.

    MAX_YAW_DISTURBANCE = 0.4
    MAX_PITCH_DISTURBANCE = -1
    # Precision between the target position and the robot position in meters
    target_precision = 0.5

    def __init__(self):
        Robot.__init__(self)

        self.time_step = int(self.getBasicTimeStep())

        # Drone state
        self.state = DroneState()

        # Mission the operator set up (filled in through POST /mission)
        self.mission = MissionConfig()
        self.mission_start = MissionStart()

        self.probability_grid = None   # set when a mission is submitted
        self.search_plan = None        # set when the mission starts
        # Row-major [row][col] Webots ENU meter centers for flight navigation.
        self.cell_waypoints = None
        # Same centers as WGS84 [latitude, longitude] for geographic clients.
        self.cell_waypoints_wgs84 = None

        # Get and enable devices.
        self.camera = self.getDevice("camera")
        self.camera.enable(self.time_step)
        self.camera_fov_limits = (self.camera.getMinFov(), self.camera.getMaxFov())
        self.imu = self.getDevice("inertial unit")
        self.imu.enable(self.time_step)
        self.gps = self.getDevice("gps")
        self.gps.enable(self.time_step)
        self.ground_sensor = self.getDevice("ground distance")
        self.ground_sensor.enable(self.time_step)
        self.gyro = self.getDevice("gyro")
        self.gyro.enable(self.time_step)
        # Lidar support
        self.lidar = self.getDevice("lidar")
        self.lidar.enable(self.time_step)
        self.lidar.enablePointCloud()

        self.spawn_emitter = self.getDevice("spawn emitter")
        self.spawn_receiver = self.getDevice("spawn receiver")
        self.spawn_receiver.enable(self.time_step)

        self.obstacle_avoider = ObstacleAvoider()

        # Commands from the Flask thread land here; the main loop picks
        # them up and clears it.
        # It holds one dict shaped like:
        #   {"type": "transit", "params": {"coords": [x, y]}}
        # "type" says which operation to run, "params" carries whatever
        # that operation needs. The main loop passes it to
        # commands.dispatch() and clears the slot back to None.
        self.pending_command = None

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
            motor.setVelocity(0)

        self.current_pose = 6 * [0]  # X, Y, Z, roll, pitch, yaw
        self.horizontal_velocity = [0.0, 0.0]
        self._pose_time = None
        self.target_altitude = None

        # Task stack: current_task runs every tick; push_task() pauses it
        # onto task_stack, finish_current_task() resumes the last one.
        # MissionStart sets the probability search task when the operator starts
        self.current_task = None
        self.task_stack = []

        # Haiden addition: RF-DETR person detection
        self.person_detector = PersonDetector(self.camera, self.state)

        # Shubham addition: coverage grid (#46)
        self.coverage = CoverageGrid(x_start=-70, y_start=0, width=50, height=30, cell_size=2)
        self.search_area = None

        # Battery (#96)
        self.battery = Battery()
        # Where the mission started
        self.home = None
        # Landing and how the mission ended (#75)
        self.landing = False
        self.ens_reason = None
        # Mission log for the results page (#103)
        self.mission_log = MissionLog()

    def set_position(self, pos):
        """
        Set the new absolute position of the robot
        Parameters:
            pos (list): [X,Y,Z,roll,pitch,yaw] current absolute position and angles
        """
        now = self.getTime()
        previous_time = getattr(self, '_pose_time', None)
        if previous_time is not None and now > previous_time:
            elapsed = now - previous_time
            previous_velocity = getattr(self, 'horizontal_velocity', [0.0, 0.0])
            self.horizontal_velocity = [
                0.8 * previous_velocity[axis] + 0.2 * (pos[axis] - self.current_pose[axis]) / elapsed
                for axis in (0, 1)]
        self._pose_time = now
        self.current_pose = pos

    def read_position(self):
        """Return the drones local X, Y, and height in meters."""
        gps_position = self.gps.getValues()

        # Flight loop waits with the motors stopped until it receives a valid GPS position
        if not all(np.isfinite(value) for value in gps_position):
            raise ValueError("Waiting for a valid GPS position")

        if self.gps.getCoordinateSystem() == self.gps.WGS84:
            # WGS84 gives latitude/longitude in degrees and altitude in meters
            latitude, longitude, gps_altitude = gps_position
            # Use the same world reference that the map supervisor exported
            coordinates = get_map_coordinates()
            # Convert degrees to local X/Y meters for drone control
            world_x, world_y = coordinates.to_local(latitude, longitude)
            # Subtract reference altitude to get the height above the world origin
            world_altitude = gps_altitude - coordinates.origin_altitude
            return world_x, world_y, world_altitude

        return gps_position

    def push_task(self, task):
        """Pause the current task and start a new one."""
        self.task_stack.append(self.current_task)   # save what we were doing
        self.current_task = task

    def finish_current_task(self):
        """Resume the most recently paused task, if there is one."""
        if self.task_stack:
            finished = self.current_task
            self.current_task = self.task_stack.pop()   # resume
            if hasattr(self.current_task, 'resume'):
                self.current_task.resume()
            print(f"{finished.name} done, resuming", self.current_task.name)
            if finished.name == "investigate":
                self.mission_log.add_event(self.getTime(), f"Investigation ended: {finished.end_reason}")
            # Investigate is over: go back to SEARCHING, but never overwrite
            # CONFIRMING or FOUND if a detection happened meanwhile.
            if (finished.name == "investigate"
                    and self.state.mission_state == MissionState.INVESTIGATING):
                self.state.mission_state = MissionState.SEARCHING

    def return_home(self, reason):
            """Stop searching and fly back home."""
            # don't start again if we are already going home
            if self.current_task.name == "return_home":
                return

            print("Going home because of", reason)
            # remember why, so we can show it when the mission ends (#75)
            self.end_reason = reason
            # save it for the results page (#103)
            now = self.getTime()
            if self.current_task.name == "investigate":
                self.mission_log.add_event(now, "Investigation interrupted: returning to launch")
            self.mission_log.add_event(now, "going home: " + reason)
            self.task_stack = []   # forget the old tasks
            self.current_task = ReturnHomeTask(self.home)
            # The investigate was dropped, so finish_current_task() won't reset this
            if self.state.mission_state == MissionState.INVESTIGATING:
                self.state.mission_state = MissionState.SEARCHING

    def end_mission(self):
        """Stop the motors and end the mission (#75)."""
        for motor in (self.front_left_motor, self.front_right_motor,
                      self.rear_left_motor, self.rear_right_motor):
            motor.setVelocity(0)
        self.landing = False
        self.state.end_reason = self.end_reason
        print("Mission ended:", self.end_reason)
         # save it for the results page (#103)
        now = self.getTime()
        self.mission_log.add_event(now, "mission ended: " + self.end_reason)
        self.mission_log.finish(self, now)
        self.mission_log.archive_status = "pending"
        self.state.mission_state = MissionState.ENDED
        archive_terminal = getattr(self, "archive_terminal", None)
        if archive_terminal:
            archive_terminal(self.mission_log)

    def steer_toward(self, target_xy):
        dx = target_xy[0] - self.current_pose[0]
        dy = target_xy[1] - self.current_pose[1]
        arrived = abs(dx) < self.target_precision and abs(dy) < self.target_precision

        angle_left = np.arctan2(dy, dx) - self.current_pose[5]
        angle_left = (angle_left + 2 * np.pi) % (2 * np.pi)
        if angle_left > np.pi:
            angle_left -= 2 * np.pi

        yaw = self.MAX_YAW_DISTURBANCE * angle_left / (2 * np.pi)
        pitch = clamp(np.log10(max(abs(angle_left), 1e-6)), self.MAX_PITCH_DISTURBANCE, 0.1)
        # Use measured world velocity projected onto the drone's forward axis.
        velocity = self.gps.getSpeedVector()
        if all(np.isfinite(v) for v in velocity[:2]):
            forward_speed = velocity[0] * np.cos(self.current_pose[5]) + velocity[1] * np.sin(self.current_pose[5])
            settings = self.mission.to_dict()["drone"]
            pitch = limit_forward_pitch(pitch, forward_speed, settings["speed_mps"])
        self.state.destination = list(target_xy)
        return yaw, pitch, arrived

    def steer_search_toward(self, target_xy):
        """Slow down near short sweep waypoints and brake before turning."""
        dx = target_xy[0] - self.current_pose[0]
        dy = target_xy[1] - self.current_pose[1]
        distance = np.hypot(dx, dy)
        heading = self.current_pose[5]
        angle = (np.arctan2(dy, dx) - heading + np.pi) % (2 * np.pi) - np.pi
        velocity = getattr(self, 'horizontal_velocity', [0.0, 0.0])
        forward_speed = velocity[0] * np.cos(heading) + velocity[1] * np.sin(heading)
        arrived = distance < self.target_precision and np.hypot(*velocity) < 0.25
        yaw = clamp(1.2 * angle, -self.MAX_YAW_DISTURBANCE, self.MAX_YAW_DISTURBANCE)
        forward = distance * max(0.0, np.cos(angle)) if abs(angle) < np.pi / 3 else 0.0
        pitch = clamp(-0.6 * forward + 1.5 * forward_speed, -0.5, 0.5)
        if distance < self.target_precision:
            yaw = 0.0
        return yaw, pitch, arrived

    def run(self):
        t1 = self.getTime()

        roll_disturbance = 0
        pitch_disturbance = 0
        yaw_disturbance = 0

        while self.step(self.time_step) != -1:
            if self.state.mission_state == MissionState.ENDED:
                with self.mission_start.lock:
                    try:
                        self.mission_start.consume_reload(self)
                    except Exception as error:
                        print(f"Native world reload could not be dispatched: {error}")
            # Read sensors
            roll, pitch, yaw = self.imu.getRollPitchYaw()
            try:
                x_pos, y_pos, altitude = self.read_position()
            except (OSError, ValueError, KeyError, TypeError, ProjError):
                self.state.position_valid = False
                # Wait for the map supervisor instead of flying with the wrong coordinates
                for motor in (self.front_left_motor, self.front_right_motor,
                              self.rear_left_motor, self.rear_right_motor):
                    motor.setVelocity(0)
                self.state.sim_tick += 1
                continue
            roll_acceleration, pitch_acceleration, _ = self.gyro.getValues()
            # Read the distance from the downward sensor to the surface
            distance = self.ground_sensor.getValue()
            # Account for drone tilt when converting the reading to vertical distance
            tilt_correction = np.cos(roll) * np.cos(pitch)
            # Ignore invalid readings and keep the previous altitude target
            if (all(np.isfinite(reading) for reading in (altitude, distance, tilt_correction))
                    and 0 <= distance < self.ground_sensor.getMaxValue() and tilt_correction > 0):
                # Calculate ground elevation, then set to 5 meters above
                # Include the sensor's 0.1 meter mounting offset
                self.target_altitude = altitude - (distance + 0.1) * tilt_correction + 10
                # when landing, aim for the ground instead of 10 m above it (#75)
                if self.landing:
                    self.target_altitude = altitude - (distance + 0.1) * tilt_correction
            # Wait for the first valid target before running flight calculations
            if self.target_altitude is None:
                continue
            self.set_position([x_pos, y_pos, altitude, roll, pitch, yaw])

            # Publish sensor readings into the shared state.
            self.state.position = [x_pos, y_pos, altitude]
            self.state.position_valid = True
            self.state.heading = yaw
            self.state.altitude = altitude

            # PBI #61: Update heartbeat every simulation step
            self.state.sim_tick += 1

            # Shubham addition: mark where the drone has been
            self.coverage.update(x_pos, y_pos, altitude)

            # Read Lidar
            obstacle_detected = self.obstacle_avoider.update(self.lidar.getRangeImage())

            # Publish Lidar readings into the shared state.
            self.state.obstacle_ahead = obstacle_detected

            # Consume pending_command from FLASK
            with self.mission_start.lock:
                try:
                    apply_camera_fov(self.camera, self.mission.to_dict()["drone"]["camera_fov_degrees"])
                    self.state.drone_settings_error = None
                except ValueError as error:
                    self.state.drone_settings_error = str(error)
                self.mission_start.consume(self)
                active = self.state.mission_state.value not in ('idle', 'ready', 'ended')
                if self.pending_command is not None:
                    cmd = self.pending_command
                    self.pending_command = None
                    if active:
                        commands.dispatch(self, cmd)
                    else:
                        commands.record_guidance(self, cmd, "processed", commands.NO_CHANGE,
                                                 "Mission not active, command ignored.")
            if not active:
                for motor in (self.front_left_motor, self.front_right_motor,
                              self.rear_left_motor, self.rear_right_motor):
                    motor.setVelocity(0)
                continue
            # remember where the mission started
            if self.home is None:
                self.home = [x_pos, y_pos]
                self.mission_log.add_event(self.getTime(), "mission started")

            # save the drone's path for the results page (#103)
            self.mission_log.add_point(x_pos, y_pos, self.getTime())

            # Use up battery while the mission is running (#96)
            # Webots gives the step time in milliseconds, so change it to minutes
            minutes = self.time_step / 1000 / 60
            self.battery.update(minutes)
            self.state.battery_percent = self.battery.percent
            self.state.low_battery = self.battery.is_low()

            # Task transitions and planner eligibility share the admission lock.
            with self.mission_start.lock:
                if self.battery.is_low():
                    self.return_home("low battery")
                if (self.current_task.name == "probability_search"
                        and (self.current_task.plan.search_complete or self.current_task.plan.exhausted)):
                    self.return_home("area searched")
                if self.current_task.name == "return_home" and self.current_task.arrived:
                    self.landing = True
                if self.landing and distance < 0.5:
                    self.end_mission()
                    continue

                if altitude > self.target_altitude - 1:
                    if self.getTime() - t1 > 0.1:
                        yaw_disturbance, pitch_disturbance, done = self.current_task.step(self)
                        if done:
                            self.finish_current_task()
                        t1 = self.getTime()
                else:
                    # Climb before continuing forward when terrain rises.
                    yaw_disturbance, pitch_disturbance = 0, 0

                self.state.current_task = self.current_task.name
                self.state.current_task_progress = self.current_task.progress()
                self.state.task_stack = [task.name for task in self.task_stack]
                self.state.task_stack_depth = len(self.task_stack)

            # Obstacle avoidance overrides the task's steering while blocked
            yaw_disturbance, pitch_disturbance = self.obstacle_avoider.override(yaw_disturbance, pitch_disturbance)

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

            # Haiden addition: RF-DETR process camera without waiting for inference
            previous_detection = self.state.detection_id
            now = self.getTime()
            with self.mission_start.lock:
                self.person_detector.update(now)
                if self.state.detection_id != previous_detection:
                    self.mission_log.add_event(now, "Possible person detected")
