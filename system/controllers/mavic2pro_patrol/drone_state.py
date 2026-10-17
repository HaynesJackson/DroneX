"""Holds the drone's current state. One instance, owned by the controller."""




class DroneState:
    def __init__(self):
        # Where the drone is, updated from sensors each tick.
        self.position = [0.0, 0.0, 0.0]
        self.heading = 0.0
        self.altitude = 0.0
        self.is_moving = False

        # What it is doing.
        self.mission_state = "idle"
        self.current_task = None
        self.task_stack = []
        self.destination = None
        self.reached_location = False

        # What it has sensed.
        self.obstacle_ahead = False
        self.person_detected = False

        # Bumped each time a command is accepted, so the UI can confirm.
        self.last_command_id = 0