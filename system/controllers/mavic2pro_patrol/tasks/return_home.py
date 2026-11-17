"""Fly back to where the mission started (#96, #75)."""

from .base import Task


class ReturnHomeTask(Task):
    name = "return_home"

    def __init__(self, home):
        # where the mission started
        self.home = home
        # becomes True once we are above home, so the drone can land
        self.arrived = False

    def step(self, drone):
        # fly toward home
        yaw, pitch, arrived = drone.steer_toward(self.home)
        if arrived:
            self.arrived = True

        # once home, stay still so the drone can land
        if self.arrived:
            return 0, 0, False

        return yaw, pitch, False

    def progress(self):
        return {"home": self.home}