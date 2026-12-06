"""Fly to a location, then sweep an outward spiral over the radius. Ends when the
spiral is finished (area covered) or the timebox expires, whichever comes first."""

import math

from .base import Task


class InvestigateTask(Task):
    name = "investigate"
    SPACING = 5.0   # meters between spiral passes; tune to the camera footprint

    def __init__(self, location, radius, timebox, spacing=SPACING):
        self.center = [float(location[0]), float(location[1])]
        self.radius = float(radius)
        self.timebox = float(timebox)      # seconds of simulation time
        self.waypoints = self._spiral(self.center, self.radius, spacing)
        self.index = 0                     # kept on the task, like PatrolTask
        self.phase = "transit"             # "transit" -> "search"
        self.deadline = None               # set on the first step
        self.time_left = self.timebox
        self.end_reason = None

    @staticmethod
    def _spiral(center, radius, spacing):
        pts, theta = [], 0.0
        while True:
            r = spacing * theta / (2 * math.pi)
            if r > radius:
                break
            pts.append([center[0] + r * math.cos(theta), center[1] + r * math.sin(theta)])
            theta += spacing / max(r, spacing)
        return pts

    def step(self, drone):
        now = drone.getTime()
        if self.deadline is None:
            self.deadline = now + self.timebox
        self.time_left = max(0.0, self.deadline - now)

        if now >= self.deadline:
            self.end_reason = "timebox expired"
            print("investigate ended:", self.end_reason)
            return 0.0, 0.0, True

        if self.phase == "transit":
            yaw, pitch, arrived = drone.steer_toward(self.center)
            if arrived:
                self.phase = "search"
            return yaw, pitch, False

        if self.index >= len(self.waypoints):
            self.end_reason = "area covered"
            print("investigate ended:", self.end_reason)
            return 0.0, 0.0, True

        yaw, pitch, arrived = drone.steer_toward(self.waypoints[self.index])
        if arrived:
            self.index += 1
        return yaw, pitch, False

    def progress(self):
        return {
            "phase": self.phase,
            "center": self.center,
            "radius": self.radius,
            "timebox": self.timebox,
            "waypoint": self.index,
            "waypoint_count": len(self.waypoints),
            "time_left": round(self.time_left, 1),
        }
