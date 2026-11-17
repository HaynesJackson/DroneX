"""Lidar-based obstacle check and turn-away steering."""

import math


class ObstacleAvoider:
    OBSTACLE_THRESHOLD = 1.0   # meters; closer than this counts as blocked
    AVOID_YAW = 0.4   # how hard to turn away from an obstacle

    def __init__(self):
        self.avoid_direction = 0   # 0 = not currently avoiding
        self.forward_band = []
        self.obstacle_detected = False

    def update(self, ranges):
        """Check the lidar scan for something ahead. Returns True if blocked."""
        # Look at the middle quarter of the scan.
        middle = len(ranges) // 2
        band_width = max(1, len(ranges) // 8)
        # Missing/invalid returns cannot establish a clear forward corridor.
        self.forward_band = [
            value if not math.isnan(value) and value >= 0 else 0.0
            for value in ranges[max(0, middle - band_width):middle + band_width]] or [0.0]

        closest_ahead = min(self.forward_band)
        self.obstacle_detected = closest_ahead < self.OBSTACLE_THRESHOLD
        return self.obstacle_detected

    def override(self, yaw_disturbance, pitch_disturbance):
        """Replace the task's steering with a turn while blocked; pass it through otherwise."""
        if not self.obstacle_detected:
            self.avoid_direction = 0   # path clear, allow a fresh decision
            return yaw_disturbance, pitch_disturbance

        # Decide a turn direction once, then hold it until clear.
        if self.avoid_direction == 0:
            clearest_index = self.forward_band.index(max(self.forward_band))
            band_center = len(self.forward_band) // 2
            if clearest_index < band_center:
                self.avoid_direction = 1    # left
            else:
                self.avoid_direction = -1   # right

        # Stop forward acceleration without cancelling the search controller's
        # positive pitch command that brakes existing forward motion.
        return self.AVOID_YAW * self.avoid_direction, max(0.0, pitch_disturbance)
