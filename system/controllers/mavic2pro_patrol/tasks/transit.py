"""Fly straight to one point, then finish."""

from .base import Task


class TransitTask(Task):
    name = "transit"

    def __init__(self, target):
        self.target = target   # [x, y]

    def step(self, drone):
        # arrived is the same as done
        return drone.steer_toward(self.target)

    def progress(self):
        return {"target": self.target}
