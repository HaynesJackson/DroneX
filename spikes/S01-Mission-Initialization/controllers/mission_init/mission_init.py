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

"""Spike 1: Mission Initialization.

Loads a mission from mission.json, validates the mission, and initializes
the Webots Mavic drone to hover at the configured search altitude.
"""

from controller import Robot
import json
import os
import sys


def clamp(value, value_min, value_max):
    return min(max(value, value_min), value_max)


def load_mission(path):
    """Load and validate the mission JSON file."""

    with open(path, "r", encoding="utf-8") as file:
        mission = json.load(file)

    required_fields = [
        "mission_id",
        "mission_type",
        "search_altitude",
    ]

    for field in required_fields:
        if field not in mission:
            raise ValueError(f"Missing required field: {field}")

    if not isinstance(mission["mission_id"], str):
        raise ValueError("mission_id must be a string")

    if not mission["mission_id"].strip():
        raise ValueError("mission_id cannot be empty")

    if mission["mission_type"] != "missing_person_search":
        raise ValueError(
            "mission_type must be 'missing_person_search'"
        )

    altitude = mission["search_altitude"]

    if not isinstance(altitude, (int, float)):
        raise ValueError("search_altitude must be a number")

    if altitude <= 0:
        raise ValueError(
            "search_altitude must be greater than 0"
        )

    if altitude > 50:
        raise ValueError(
            "search_altitude must not exceed 50 meters"
        )

    return mission


class Mavic(Robot):
    """Webots Mavic controller used for mission initialization."""

    K_VERTICAL_THRUST = 68.5
    K_VERTICAL_OFFSET = 0.6
    K_VERTICAL_P = 3.0
    K_ROLL_P = 50.0
    K_PITCH_P = 30.0

    ALTITUDE_TOLERANCE = 0.5

    def __init__(self, mission):
        Robot.__init__(self)

        self.mission = mission
        self.time_step = int(self.getBasicTimeStep())

        self.target_altitude = float(
            mission["search_altitude"]
        )

        self.mission_state = "INITIALIZING"
        self.mission_ready = False

        # Get and enable devices.
        self.camera = self.getDevice("camera")
        self.camera.enable(self.time_step)

        self.imu = self.getDevice("inertial unit")
        self.imu.enable(self.time_step)

        self.gps = self.getDevice("gps")
        self.gps.enable(self.time_step)

        self.gyro = self.getDevice("gyro")
        self.gyro.enable(self.time_step)

        # Motors.
        self.front_left_motor = self.getDevice(
            "front left propeller"
        )

        self.front_right_motor = self.getDevice(
            "front right propeller"
        )

        self.rear_left_motor = self.getDevice(
            "rear left propeller"
        )

        self.rear_right_motor = self.getDevice(
            "rear right propeller"
        )

        self.camera_pitch_motor = self.getDevice(
            "camera pitch"
        )

        self.camera_pitch_motor.setPosition(0.7)

        motors = [
            self.front_left_motor,
            self.front_right_motor,
            self.rear_left_motor,
            self.rear_right_motor,
        ]

        for motor in motors:
            motor.setPosition(float("inf"))
            motor.setVelocity(1.0)

    def print_mission(self):
        """Print the mission that was loaded."""

        print("")
        print("========================================")
        print("DroneX Mission Initialization")
        print("========================================")
        print(
            f"Mission ID: {self.mission['mission_id']}"
        )
        print(
            f"Mission type: "
            f"{self.mission['mission_type']}"
        )
        print(
            f"Search altitude: "
            f"{self.target_altitude:.1f} m"
        )
        print(
            f"Mission state: {self.mission_state}"
        )
        print("========================================")
        print("")

    def set_state(self, new_state):
        """Update and report the mission state."""

        if new_state != self.mission_state:
            old_state = self.mission_state
            self.mission_state = new_state

            print(
                f"Mission state: "
                f"{old_state} -> {new_state}"
            )

    def run(self):
        """Run the mission initialization test."""

        self.print_mission()

        self.set_state("READY")

        status_counter = 0

        while self.step(self.time_step) != -1:

            # Read drone sensors.
            roll, pitch, _ = self.imu.getRollPitchYaw()

            _, _, altitude = self.gps.getValues()

            roll_acceleration, pitch_acceleration, _ = (
                self.gyro.getValues()
            )

            altitude_error = (
                self.target_altitude - altitude
            )

            # Mission state logic.
            if (
                abs(altitude_error)
                <= self.ALTITUDE_TOLERANCE
            ):
                self.set_state("SEARCH_READY")

                if not self.mission_ready:
                    self.mission_ready = True

                    print("")
                    print(
                        "Mission initialized successfully."
                    )
                    print(
                        f"Drone reached configured "
                        f"search altitude: "
                        f"{altitude:.2f} m"
                    )
                    print(
                        "Drone is maintaining hover."
                    )
                    print("")

            else:
                self.set_state("ASCENDING")

            # Stabilization inputs.
            roll_input = (
                self.K_ROLL_P
                * clamp(roll, -1.0, 1.0)
                + roll_acceleration
            )

            pitch_input = (
                self.K_PITCH_P
                * clamp(pitch, -1.0, 1.0)
                + pitch_acceleration
            )

            yaw_input = 0.0

            clamped_difference_altitude = clamp(
                self.target_altitude
                - altitude
                + self.K_VERTICAL_OFFSET,
                -1.0,
                1.0,
            )

            vertical_input = (
                self.K_VERTICAL_P
                * pow(clamped_difference_altitude, 3.0)
            )

            # Motor inputs.
            front_left_motor_input = (
                self.K_VERTICAL_THRUST
                + vertical_input
                - yaw_input
                + pitch_input
                - roll_input
            )

            front_right_motor_input = (
                self.K_VERTICAL_THRUST
                + vertical_input
                + yaw_input
                + pitch_input
                + roll_input
            )

            rear_left_motor_input = (
                self.K_VERTICAL_THRUST
                + vertical_input
                + yaw_input
                - pitch_input
                - roll_input
            )

            rear_right_motor_input = (
                self.K_VERTICAL_THRUST
                + vertical_input
                - yaw_input
                - pitch_input
                + roll_input
            )

            self.front_left_motor.setVelocity(
                front_left_motor_input
            )

            self.front_right_motor.setVelocity(
                -front_right_motor_input
            )

            self.rear_left_motor.setVelocity(
                -rear_left_motor_input
            )

            self.rear_right_motor.setVelocity(
                rear_right_motor_input
            )

            # Print status periodically.
            status_counter += 1

            if status_counter >= 100:
                print(
                    f"Altitude: {altitude:.2f} m | "
                    f"Target: "
                    f"{self.target_altitude:.2f} m | "
                    f"State: {self.mission_state}"
                )

                status_counter = 0


def main():
    """Load the mission and start the Webots controller."""

    controller_dir = os.path.dirname(
        os.path.abspath(__file__)
    )

    mission_path = os.path.abspath(
        os.path.join(
            controller_dir,
            "..",
            "..",
            "mission.json",
        )
    )

    print(f"Loading mission from: {mission_path}")

    try:
        mission = load_mission(mission_path)

        print("Mission validated successfully")
        print(
            f"Mission ID: {mission['mission_id']}"
        )
        print(
            f"Mission type: "
            f"{mission['mission_type']}"
        )
        print(
            f"Search altitude: "
            f"{mission['search_altitude']} m"
        )

    except FileNotFoundError:
        print("")
        print("MISSION INITIALIZATION FAILED")
        print(
            f"mission.json was not found at:"
        )
        print(mission_path)
        sys.exit(1)

    except json.JSONDecodeError as error:
        print("")
        print("MISSION INITIALIZATION FAILED")
        print(
            f"Invalid JSON syntax: {error}"
        )
        sys.exit(1)

    except ValueError as error:
        print("")
        print("MISSION INITIALIZATION FAILED")
        print(error)
        sys.exit(1)

    robot = Mavic(mission)
    robot.run()


if __name__ == "__main__":
    main()