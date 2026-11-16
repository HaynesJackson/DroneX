from .base import Task


class ProbabilitySearch(Task):
    name = "probability_Search"

    def __init__(self, plan, cell_waypoints):
        self.plan = plan
        self.cell_waypoints = cell_waypoints
        self.target_cell = None
        self.arrived = False

    def get_target_waypoints(self):
        cell = self.plan.get_next_cell()
        if cell != self.target_cell:
            self.target_cell = cell
            self.arrived = False
        if cell is None:
            return None
        row, col = cell
        return self.cell_waypoints[row][col]

    def step(self, drone):
        target_waypoints = self.get_target_waypoints()
        if target_waypoints is None:
            return 0.0, 0.0, False # No more cells to search

        yaw, pitch, self.arrived = drone.steer_toward(target_waypoints)
        if self.arrived:
            return 0.0, 0.0, False # Wait for the cell search from #38
        return yaw, pitch, False # still looking for target cell

    def complete_current_cell(self):
        # Called by #38 after the local search finishes, not just on arrival
        if not self.arrived:
            return False
        if (self.target_cell != self.plan.current_cell
            or self.target_cell in self.plan.excluded_cells):
            return False

        self.plan.complete_current_cell()
        self.target_cell = None
        self.arrived = False
        return True

    def progress(self):
        return {
            "target_cell": list(self.target_cell) if self.target_cell else None,
            "arrived": self.arrived,
            "completed_cells": len(self.plan.completed_cells),
            "excluded_cells": len(self.plan.excluded_cells),
        }
