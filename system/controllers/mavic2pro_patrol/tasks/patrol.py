"""Loop through a list of waypoints forever."""

from .base import Task


class PatrolTask(Task):
    name = "patrol"

    def __init__(self, waypoints):
        self.waypoints = waypoints   # list of [x, y]
        self.index = 0               # waypoint we're heading to; kept across interruptions

    def step(self, drone):
        yaw, pitch, arrived = drone.steer_toward(self.waypoints[self.index])
        if arrived:
            # Advance with wraparound and steer toward the new waypoint this tick
            self.index = (self.index + 1) % len(self.waypoints)
            yaw, pitch, _ = drone.steer_toward(self.waypoints[self.index])
        return yaw, pitch, False   # patrol never finishes on its own
