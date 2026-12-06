"""Holds the drone's current state. One instance, owned by the controller."""

from enum import Enum


class MissionState(Enum):
    IDLE = "idle"  # No valid mission
    READY = "ready"  # Valid mission submitted, waiting to start
    SEARCHING = "searching"  # Running the main search
    INVESTIGATING = "investigating"  # Doing a time-boxed operator task
    CONFIRMING = "confirming"  # Person detected, waiting for operator confirmation
    FOUND = "found"  # Operator confirmed the person
    ENDED = "ended" # Drone landed back home, mission is over (#75)


class DroneState:
    def __init__(self):
        # Where the drone is, updated from sensors each tick
        self.position = [0.0, 0.0, 0.0]
        self.position_valid = False
        self.drone_settings_error = None
        self.heading = 0.0
        self.altitude = 0.0
        self.is_moving = False

        # PBI #61: Simulation heartbeat
        self.sim_tick = 0

        # What it is doing
        self.mission_state = MissionState.IDLE
        self.mission = None
        self.current_task = None
        self.current_task_progress = {}
        self.task_stack = []
        self.destination = None
        self.reached_location = False

        # What it has sensed
        self.obstacle_ahead = False
        self.person_detected = False
        self.detection_jpg = None
        self.detection_id = 0
        self.detection_pending = False
        self.detection_location = None
        self.detection_captured_at = None
        self.detection_detected_at = None
        self.task_stack_depth = 0

        # KR-07 (#96): battery
        self.battery_percent = 100
        self.low_battery = False
        # How the mission ended (#75)
        self.end_reason = None

        # Bumped each time a command is accepted, so the UI can confirm
        self.last_command_id = 0

        # See HTTP interface
        self.last_guidance = None
        self.active_guidance = []

    def to_dict(self):
        """Convert to plain types so it can be sent as JSON."""
        return {
            "position": self.position,
            "position_valid": self.position_valid,
            "drone_settings_error": self.drone_settings_error,
            "heading": self.heading,
            "altitude": self.altitude,
            "is_moving": self.is_moving,
            "sim_tick": self.sim_tick,
            "mission_state": self.mission_state.value,  # convert enum to plain type
            "current_task": self.current_task,
            "current_task_progress": self.current_task_progress,
            "task_stack": self.task_stack,
            "destination": self.destination,
            "reached_location": self.reached_location,
            "obstacle_ahead": self.obstacle_ahead,
            "person_detected": self.person_detected,
            "last_command_id": self.last_command_id,
            "detection_id" : self.detection_id,
            "detection_location": self.detection_location,
            "detection_captured_at": self.detection_captured_at,
            "detection_detected_at": self.detection_detected_at,
            "detection_pending": self.detection_pending,
            "task_stack_depth": self.task_stack_depth,
            "battery_percent": round(self.battery_percent, 1),
            "low_battery": self.low_battery,
            "end_reason" : self.end_reason,
            "last_guidance": self.last_guidance,
            "active_guidance": self.active_guidance,
        }
