"""Search each probability cell with a saved square spiral and lidar reflex."""

import math

from spiral_search import distance_to_segment, square_spiral
from .base import Task


class ProbabilitySearch(Task):
    name = "probability_search"
    NO_PROGRESS_TIMEOUT = 30.0
    MIN_PROGRESS = 0.1
    MAX_SEGMENT_RETRIES = 2

    def __init__(self, plan, cell_waypoints, grid=None, spacing=2.0, edge_inset=None):
        self.plan = plan
        self.cell_waypoints = cell_waypoints
        self.spacing = spacing
        self.cell_size = float(grid["cell_size"]) if grid else self._infer_cell_size()
        self.edge_inset = min(spacing / 2, self.cell_size / 4) if edge_inset is None else edge_inset
        if (not all(math.isfinite(value) for value in (spacing, self.cell_size, self.edge_inset))
                or spacing <= 0 or self.cell_size <= 0
                or not 0 <= self.edge_inset < self.cell_size / 2):
            raise ValueError("Search size/spacing must be positive, with an inset smaller than half a cell.")
        self.target_cell = None
        self.arrived = False
        self.phase = "transit"
        self.waypoints = []
        self.waypoint_index = 0
        self.cell_search_complete = False
        self.last_completed_cell = None
        self._return_to_anchor = False
        self._was_avoiding = False
        self._segment_retries = 0
        self._hold_point = None
        self._reset_progress()

    def _infer_cell_size(self):
        distances = [math.dist(a, b) for row in self.cell_waypoints for a, b in zip(row, row[1:])]
        distances += [math.dist(a[0], b[0]) for a, b in
                      zip(self.cell_waypoints, self.cell_waypoints[1:]) if a and b]
        return min((distance for distance in distances if distance > 0), default=self.spacing)

    def _reset_progress(self):
        self._goal = None
        self._best_distance = math.inf
        self._progress_at = None

    def resume(self):
        """Rejoin the saved sweep anchor without charging operator time as a stall."""
        self._reset_progress()
        self._hold_point = None
        self._was_avoiding = False
        self._return_to_anchor = self.arrived and self.waypoint_index < len(self.waypoints)

    def get_target_waypoints(self):
        cell = self.plan.get_next_cell()
        if cell != self.target_cell:
            self.target_cell = cell
            self.arrived = self.cell_search_complete = False
            self.waypoints = []
            self.waypoint_index = self._segment_retries = 0
            self._return_to_anchor = self._was_avoiding = False
            self._hold_point = None
            self._reset_progress()
        if cell is None:
            self.phase = "complete" if self.plan.search_complete else "incomplete"
            return None
        row, col = cell
        return self.cell_waypoints[row][col]

    @staticmethod
    def _position(drone):
        pose = getattr(drone, "current_pose", None)
        return list((pose if pose is not None else drone.state.position)[:2])

    @staticmethod
    def _steer(drone, target):
        steer = getattr(drone, "steer_search_toward", None)
        return (steer if steer is not None else drone.steer_toward)(target)

    def _hold(self, drone):
        if self._hold_point is None:
            self._hold_point = self._position(drone)
        yaw, pitch, _ = self._steer(drone, self._hold_point)
        return yaw, pitch, False

    def _drive(self, drone, target):
        distance = math.dist(self._position(drone), target)
        now = getattr(drone, "getTime", lambda: 0.0)()
        if target != self._goal:
            self._goal = list(target)
            self._best_distance, self._progress_at = distance, now
        elif distance <= self._best_distance - self.MIN_PROGRESS:
            self._best_distance, self._progress_at = distance, now
        yaw, pitch, arrived = self._steer(drone, target)
        stalled = now - self._progress_at >= self.NO_PROGRESS_TIMEOUT
        return yaw, pitch, arrived, stalled

    def _block_cell(self, reason):
        self.plan.block_current_cell(reason)
        self.target_cell = None
        self.arrived = self.cell_search_complete = False
        self.waypoints = []
        self.waypoint_index = 0
        self.phase = "incomplete"
        self._return_to_anchor = self._was_avoiding = False
        self._hold_point = None
        self._reset_progress()

    def _rejoin_segment(self):
        self._segment_retries += 1
        if self._segment_retries > self.MAX_SEGMENT_RETRIES:
            self._block_cell("Could not retrace the required sweep segment after two retries.")
            return False
        self._return_to_anchor = True
        self._reset_progress()
        return True

    def step(self, drone):
        center = self.get_target_waypoints()
        if center is None:
            return self._hold(drone)
        avoiding = bool(getattr(drone.state, "obstacle_ahead", False))
        target = center
        if self.arrived:
            anchor = self.waypoints[self.waypoint_index - 1]
            target = self.waypoints[self.waypoint_index]
            tolerance = min(self.spacing / 2, getattr(drone, "target_precision", 0.5))
            missed = distance_to_segment(self._position(drone), anchor, target) > tolerance + 1e-6
            if not avoiding and not self._return_to_anchor and (self._was_avoiding or missed):
                if not self._rejoin_segment():
                    return self._hold(drone)
            if self._return_to_anchor:
                target = anchor
        self._was_avoiding = avoiding
        self.phase = "avoiding" if avoiding else "search" if self.arrived else "transit"
        yaw, pitch, reached, stalled = self._drive(drone, target)
        if stalled and (avoiding or not reached):
            self._block_cell("No progress toward the search waypoint for 30 simulation seconds.")
            return self._hold(drone)
        if reached and not avoiding:
            if not self.arrived:
                half = self.cell_size / 2 - self.edge_inset
                self.waypoints = square_spiral(
                    (center[0] - half, center[0] + half, center[1] - half, center[1] + half),
                    spacing=self.spacing, max_step=min(1.0, self.spacing))
                self.waypoint_index = 1
                self.arrived = True
                self.phase = "search"
            elif self._return_to_anchor:
                self._return_to_anchor = False
            else:
                self.waypoint_index += 1
                self._segment_retries = 0
                if self.waypoint_index == len(self.waypoints):
                    self.complete_current_cell()
            self._reset_progress()
        return yaw, pitch, False

    def complete_current_cell(self):
        """Center arrival and obstacle bypasses cannot finish a cell."""
        if (not self.arrived or not self.waypoints or self.waypoint_index < len(self.waypoints)
                or self._return_to_anchor or self._was_avoiding
                or self.target_cell != self.plan.current_cell
                or self.target_cell in self.plan.excluded_cells):
            return False
        if not self.plan.complete_current_cell():
            return False
        self.last_completed_cell = self.target_cell
        self.cell_search_complete = True
        self.target_cell = None
        self.arrived = False
        self.phase = ("complete" if self.plan.search_complete else
                      "incomplete" if self.plan.exhausted else "transit")
        return True

    @property
    def search_complete(self):
        return self.plan.search_complete

    def progress(self):
        return {
            "target_cell": list(self.target_cell) if self.target_cell is not None else None,
            "arrived": self.arrived,
            "phase": self.phase,
            "waypoint": self.waypoint_index,
            "waypoint_count": len(self.waypoints),
            "completed_cells": len(self.plan.completed_cells),
            "excluded_cells": len(self.plan.excluded_cells),
            "blocked_cells": len(self.plan.blocked_cells),
            "blocked_reasons": [{"cell": list(cell), "reason": reason}
                                for cell, reason in sorted(self.plan.blocked_cells.items())],
            "cell_search_complete": self.cell_search_complete,
            "search_complete": self.search_complete,
            "completion_reason": self.plan.completion_reason,
            "last_completed_cell": list(self.last_completed_cell) if self.last_completed_cell is not None else None,
        }
