"""Battery for KR-07 (#96)."""


class Battery:
    # Keeps track of how much battery the drone has left

    def __init__(self):
        # battery starts full
        self.percent = 100

    def update(self, minutes):
        # a full battery lasts 1000 minutes, so take away the part we just used
        self.percent = self.percent - (minutes / 1000 * 100)

        # battery can't go below 0
        if self.percent < 0:
            self.percent = 0

    def is_low(self):
        # battery is low at 20% or less
        return self.percent <= 20