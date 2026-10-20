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

"""Example of Python controller for Mavic patrolling around the house.
   Open the robot window to see the camera view.
   This demonstrates how to go to specific world coordinates using its GPS, imu and gyroscope.
   The drone reaches a given altitude and patrols from waypoint to waypoint."""

# Haidens addition: RF-DETR Missing person detection
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from rfdetr import RFDETRLarge
import cv2
# End of Addition

from drone_state import DroneState # Drone state PR4 
import threading
from flask import Flask, jsonify, request, render_template
from flask_cors import CORS


from controller import Robot
import sys
try:
    import numpy as np
except ImportError:
    sys.exit("Warning: 'numpy' module not found.")


def clamp(value, value_min, value_max):
    return min(max(value, value_min), value_max)


class Mavic (Robot):
    OBSTACLE_THRESHOLD = 1.0   # meters; closer than this counts as blocked
    AVOID_YAW = 0.4   # how hard to turn away from an obstacle
    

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

        # Get and enable devices.
        self.camera = self.getDevice("camera")
        self.camera.enable(self.time_step)
        self.imu = self.getDevice("inertial unit")
        self.imu.enable(self.time_step)
        self.gps = self.getDevice("gps")
        self.gps.enable(self.time_step)
        self.gyro = self.getDevice("gyro")
        self.gyro.enable(self.time_step)
        # Lidar support
        self.lidar = self.getDevice("lidar")
        self.lidar.enable(self.time_step)
        self.lidar.enablePointCloud()
        
        self.avoid_direction = 0   # 0 = not currently avoiding

        # Commands from the Flask thread land here; the main loop picks
        # them up and clears it. 
        # It holds one dict shaped like:
        #   {"type": "FlyA-B", "params": {"cords": [x, y,]}}
        # "type" says which operation to run, "params" carries whatever
        # that operation needs. The main loop reads this, switches on
        # "type", and clears the slot back to None.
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
            motor.setVelocity(1)

        self.current_pose = 6 * [0]  # X, Y, Z, yaw, pitch, roll
        self.target_position = [0, 0, 0]
        self.target_index = 0
        self.target_altitude = 0
        self.transit_target = None

        # Haiden addition:
        self.setup_person_detection()

        # Haiden addition: RF-DETR
        # Adds object detection to the camera feed without changing flight logic
        # Only the camera read and visualization use the Webots/main thread

    def setup_person_detection(self):
        #Load local model weights and config
        project = Path(__file__).resolve().parents[2]
        weights = project / "models" / "weights.pt"
        self.detection_folder = project / "camera_images"
        self.detection_folder.mkdir(parents=True, exist_ok=True)

        self.last_detection_capture = -1.0
        self.detection_future = None
        self.detection_frame = None

        print("Loading RF-DETR model...", flush=True)
        self.detection_model = RFDETRLarge(pretrain_weights=str(weights), num_classes=1)
        print("RF-DETR model loaded.", flush=True)
        self.detection_executor = ThreadPoolExecutor(max_workers=1)

    def detect_person(self, frame):
        # Run RF-DETR detection on the frame
        rgb_image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return self.detection_model.predict(rgb_image, threshold=0.5)

    def update_person_detection(self):
        # Finished Inference is read on the main thread
        if self.detection_future is not None and self.detection_future.done():
            try:
                results = self.detection_future.result()
                annotated = self.detection_frame.copy()

                #Share detection status with Dronstate.py
                self.state.person_detected = len(results) > 0

                for box, score in zip(results.xyxy, results.confidence):
                    x1, y1, x2, y2 = map(int, box)
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    label = f"Person: {score:.2%}"
                    cv2.putText(annotated, label, (x1, max(y1 - 10, 20)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
                    print(label)

                cv2.imwrite(str(self.detection_folder / "drone_detection.png"), annotated)
                cv2.imshow("Drone Detection", annotated)
            except Exception as error:
                print(f"Error during detection: {error}")
            finally:
                self.detection_future = None
                self.detection_frame = None

        # Capture once per second; Never queues more than one inference at a time
        if self.getTime() - self.last_detection_capture >= 1.0:
            if self.detection_future is None:
                raw = self.camera.getImage()
                if raw is not None:
                    width = self.camera.getWidth()
                    height = self.camera.getHeight()
                    bgra = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
                    image = cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
                    self.detection_frame = image.copy()
                    self.detection_future = self.detection_executor.submit(self.detect_person, image.copy())
            self.last_detection_capture = self.getTime()

        cv2.waitKey(1)  # Needed for OpenCV window to update
# End of Haidens addition
                        

    def set_position(self, pos):
        """
        Set the new absolute position of the robot
        Parameters:
            pos (list): [X,Y,Z,yaw,pitch,roll] current absolute position and angles
        """
        self.current_pose = pos

    def move_to_target(self, waypoints, verbose_movement=False, verbose_target=False):
        """
        Move the robot to the given coordinates
        Parameters:
            waypoints (list): list of X,Y coordinates
            verbose_movement (bool): whether to print remaning angle and distance or not
            verbose_target (bool): whether to print targets or not
        Returns:
            yaw_disturbance (float): yaw disturbance (negative value to go on the right)
            pitch_disturbance (float): pitch disturbance (negative value to go forward)
        """

        if self.target_position[0:2] == [0, 0]:  # Initialization
            self.target_position[0:2] = waypoints[0]
            if verbose_target:
                print("First target: ", self.target_position[0:2])

        # if the robot is at the position with a precision of target_precision
        if all([abs(x1 - x2) < self.target_precision for (x1, x2) in zip(self.target_position, self.current_pose[0:2])]):

            self.target_index += 1
            if self.target_index > len(waypoints) - 1:
                self.target_index = 0
            self.target_position[0:2] = waypoints[self.target_index]
            if verbose_target:
                print("Target reached! New target: ",
                      self.target_position[0:2])

        # This will be in ]-pi;pi]
        self.target_position[2] = np.arctan2(
            self.target_position[1] - self.current_pose[1], self.target_position[0] - self.current_pose[0])
        # This is now in ]-2pi;2pi[
        angle_left = self.target_position[2] - self.current_pose[5]
        # Normalize turn angle to ]-pi;pi]
        angle_left = (angle_left + 2 * np.pi) % (2 * np.pi)
        if (angle_left > np.pi):
            angle_left -= 2 * np.pi

        # Turn the robot to the left or to the right according the value and the sign of angle_left
        yaw_disturbance = self.MAX_YAW_DISTURBANCE * angle_left / (2 * np.pi)
        # non proportional and decreasing function
        pitch_disturbance = clamp(
            np.log10(abs(angle_left)), self.MAX_PITCH_DISTURBANCE, 0.1)

        if verbose_movement:
            distance_left = np.sqrt(((self.target_position[0] - self.current_pose[0]) ** 2) + (
                (self.target_position[1] - self.current_pose[1]) ** 2))
            print("remaning angle: {:.4f}, remaning distance: {:.4f}".format(
                angle_left, distance_left))
        return yaw_disturbance, pitch_disturbance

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
        return yaw, pitch, arrived

    def run(self):
        t1 = self.getTime()

        roll_disturbance = 0
        pitch_disturbance = 0
        yaw_disturbance = 0

        # Specify the patrol coordinates
        waypoints = [[-30, 20], [-60, 20], [-60, 10], [-30, 5]]
        # target altitude of the robot in meters
        self.target_altitude = 2

        while self.step(self.time_step) != -1:
            # Read sensors
            roll, pitch, yaw = self.imu.getRollPitchYaw()
            x_pos, y_pos, altitude = self.gps.getValues()
            roll_acceleration, pitch_acceleration, _ = self.gyro.getValues()
            self.set_position([x_pos, y_pos, altitude, roll, pitch, yaw])

            # Publish sensor readings into the shared state.
            self.state.position = [x_pos, y_pos, altitude]
            self.state.heading = yaw
            self.state.altitude = altitude

                # Read Lidar 
            ranges = self.lidar.getRangeImage()

            
            # Look at the middle third of the scan.
            middle = len(ranges) // 2
            band_width = len(ranges) // 8
            forward_band = ranges[middle - band_width : middle + band_width]

            closest_ahead = min(forward_band)
            obstacle_detected = closest_ahead < self.OBSTACLE_THRESHOLD

            # Publish Lidar readings into the shared state.
            self.state.obstacle_ahead = obstacle_detected


            # Consume pending_command from FLASK
            if self.pending_command is not None:
                cmd = self.pending_command
                self.pending_command = None
                if cmd["type"] == "transit":
                    self.state.task_stack.append(self.state.current_task)   # save what we were doing
                    self.state.current_task = "transit"
                    self.transit_target = cmd["params"]["coords"]
                    print("interrupt: transit to", self.transit_target)
            
            # Move to target 
                        # Move to target
            if altitude > self.target_altitude - 1:
                if self.getTime() - t1 > 0.1:
                    match self.state.current_task:
                        case None:
                            yaw_disturbance, pitch_disturbance = self.move_to_target(waypoints)

                        case "transit":
                            yaw_disturbance, pitch_disturbance, arrived = self.steer_toward(self.transit_target)
                            if arrived:
                                self.state.current_task = self.state.task_stack.pop()   # resume
                                print("transit done, resuming", self.state.current_task)

                        case _:
                            print("unknown task type:", self.state.current_task)
                            yaw_disturbance = 0.0
                            pitch_disturbance = 0.0
                    t1 = self.getTime()
                
            if obstacle_detected:
                # Decide a turn direction once, then hold it until clear.
                if self.avoid_direction == 0:
                    clearest_index = forward_band.index(max(forward_band))
                    band_center = len(forward_band) // 2
                    if clearest_index < band_center:
                        self.avoid_direction = 1    # left
                    else:
                        self.avoid_direction = -1   # right

                yaw_disturbance = self.AVOID_YAW * self.avoid_direction
                pitch_disturbance = 0.0
            else:
                self.avoid_direction = 0   # path clear, allow a fresh decision
            
    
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
            self.update_person_detection()

# To use this controller, the basicTimeStep should be set to 8 and the defaultDamping
# with a linear and angular damping both of 0.5
robot = Mavic()

# Flask
app = Flask(__name__)
CORS(app) 


# serving webUI control plane handler
@app.route("/", methods=["GET"])
def handle_ui():
    """Returns the web UI in ~/system/index.html"""
    return render_template('index.html')

@app.route("/state", methods=["GET"])
def get_state():
    """Return the current drone state as JSON."""
    return jsonify(robot.state.to_dict())

@app.route("/command", methods=["POST"])
def post_command():
    """Accept a command from the operator interface."""
    command = request.json
    robot.pending_command = command
    robot.state.last_command_id += 1 # Bumps counter as acknowledgment 
    return jsonify({"status": "accepted", "command_id": robot.state.last_command_id})


def run_server():
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)


# Flask blocks, runs on own thread. 
# daemon=True: dies when the controller does.
server_thread = threading.Thread(target=run_server, daemon=True)
server_thread.start()

robot.run()
