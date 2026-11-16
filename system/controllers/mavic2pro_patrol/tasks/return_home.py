"""Fly back to where the mission started (#96, #75)."""

from .base import Task


class ReturnHomeTask(Task):
    name = "return_home"

    def __init__(self, home):
        # where the mission started
        self.home = home

    def step(self, drone):
        # fly toward home
        yaw, pitch, arrived = drone.steer_toward(self.home)

        # stay at home once we get there
        if arrived:
            return 0, 0, False

        return yaw, pitch, False

    def progress(self):
        return {"home": self.home}