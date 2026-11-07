"""Coverage grid for #46. Keeps track of which parts of the search area the drone has already flown over."""


class CoverageGrid:
    """Splits the search area into squares (cells). Each cell is either 'unseen' or 'swept'."""

    def __init__(self, x_start, y_start, width, height, cell_size=2):
        self.x_start = x_start
        self.y_start = y_start
        self.cell_size = cell_size
        self.cols = int(width / cell_size)
        self.rows = int(height / cell_size)

        # make the grid, every cell starts as unseen
        self.cells = []
        for r in range(self.rows):
            self.cells.append(["unseen"] * self.cols)

    def get_cell(self, x, y):
        """Find which cell the drone is in. Returns None if it's outside the area."""
        col = int((x - self.x_start) / self.cell_size)
        row = int((y - self.y_start) / self.cell_size)

        if row < 0 or row >= self.rows or col < 0 or col >= self.cols:
            return None
        return row, col

    def update(self, x, y, altitude):
        """Mark the cell under the drone as swept. Runs every step."""
        # skip if the drone is still on the ground
        if altitude < 0.5:
            return

        cell = self.get_cell(x, y)
        if cell is not None:
            row, col = cell
            self.cells[row][col] = "swept"

    def coverage_percent(self):
        """How much of the area has been searched, from 0 to 100."""
        swept = 0
        for row in self.cells:
            swept += row.count("swept")

        total = self.rows * self.cols
        return round(swept / total * 100, 1)

    def nearest_unseen(self, x, y):
        """Find the closest cell the drone hasn't searched yet."""
        closest = None
        shortest = 999999

        for r in range(self.rows):
            for c in range(self.cols):
                if self.cells[r][c] == "unseen":
                    # middle of this cell
                    cx = self.x_start + (c + 0.5) * self.cell_size
                    cy = self.y_start + (r + 0.5) * self.cell_size
                    dist = ((cx - x) ** 2 + (cy - y) ** 2) ** 0.5

                    if dist < shortest:
                        shortest = dist
                        closest = [cx, cy]

        return closest

    def to_dict(self):
        """Turn the grid into a dict so it can be sent as JSON."""
        return {
            "cell_size": self.cell_size,
            "rows": self.rows,
            "cols": self.cols,
            "coverage_percent": self.coverage_percent(),
            "cells": self.cells,
        }
