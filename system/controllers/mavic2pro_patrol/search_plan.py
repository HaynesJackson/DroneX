def select_next_cell(probabilities, completed_cells, excluded_cells, blocked_cells=None):
    # Selects the next best cell to search based on the probability map
    best_cell = None
    best_probability = 0.0

    for row, prob_row in enumerate(probabilities):
        for col, prob in enumerate(prob_row):
            cell = (row, col)
            if (cell in completed_cells or cell in excluded_cells
                    or blocked_cells is not None and cell in blocked_cells):
                continue
            if prob > best_probability:
                best_probability = prob
                best_cell = cell

    return best_cell


class search_plan:
    def __init__(self, probabilities):
        self.probabilities = probabilities
        self.current_cell = None
        self.completed_cells = set()
        self.excluded_cells = set()
        # Operator-selected cells are searched in insertion order before the
        # normal probability ranking. The current target is kept separately.
        self.priority_queue = []
        # Failed cells remain incomplete, rather than being called searched.
        self.blocked_cells = {}

    @property
    def prioritized_cells(self):
        """Pending priority cells in the order they will be searched."""
        return [list(cell) for cell in self.priority_queue]

    def valid_cell(self, cell):
        if not isinstance(cell, (list, tuple)) or len(cell) != 2:
            return False
        row, col = cell
        return (isinstance(row, int) and not isinstance(row, bool)
                and isinstance(col, int) and not isinstance(col, bool)
                and 0 <= row < len(self.probabilities)
                and 0 <= col < len(self.probabilities[row]))

    def _eligible(self, cell):
        return (cell not in self.completed_cells
                and cell not in self.excluded_cells
                and cell not in self.blocked_cells)

    def prioritize_cell(self, cell):
        """Append an eligible, inactive cell to the operator priority queue."""
        if not self.valid_cell(cell):
            return False
        cell = tuple(cell)
        if (not self._eligible(cell) or cell == self.current_cell
                or cell in self.priority_queue):
            return False
        self.priority_queue.append(cell)
        return True

    def unprioritize_cell(self, cell):
        """Remove a pending priority cell without changing the active target."""
        if not self.valid_cell(cell):
            return False
        cell = tuple(cell)
        if cell not in self.priority_queue:
            return False
        self.priority_queue.remove(cell)
        return True

    def unexclude_cell(self, cell):
        """Restore an excluded, uncompleted cell to normal search eligibility."""
        if not self.valid_cell(cell):
            return False
        cell = tuple(cell)
        if cell not in self.excluded_cells:
            return False
        self.excluded_cells.remove(cell)
        return True

    def clear_guidance(self):
        """Clear pending operator priorities and exclusions, preserving progress."""
        excluded_count = len(self.excluded_cells)
        priority_count = len(self.priority_queue)
        self.excluded_cells.clear()
        self.priority_queue.clear()
        return excluded_count, priority_count

    def get_next_cell(self):
        # Keeps the current target until completed or excluded
        if (self.current_cell is not None
            and self.current_cell not in self.completed_cells
            and self.current_cell not in self.excluded_cells
            and self.current_cell not in self.blocked_cells):
            return self.current_cell

        # Skip stale queue entries defensively, then consume the next pending
        # priority before falling back to probability order.
        while self.priority_queue:
            cell = self.priority_queue.pop(0)
            if self._eligible(cell):
                self.current_cell = cell
                return cell
        self.current_cell = select_next_cell(
            self.probabilities, self.completed_cells, self.excluded_cells, self.blocked_cells)
        return self.current_cell

    def complete_current_cell(self):
        cell = self.current_cell
        self.current_cell = None
        if cell is not None and cell in self.priority_queue:
            self.priority_queue.remove(cell)
        if cell is None or cell in self.excluded_cells or cell in self.blocked_cells:
            return False
        self.completed_cells.add(cell)
        return True

    def block_current_cell(self, reason):
        cell = self.current_cell
        self.current_cell = None
        if cell is not None and cell in self.priority_queue:
            self.priority_queue.remove(cell)
        if cell is None or cell in self.excluded_cells or cell in self.completed_cells:
            return False
        self.blocked_cells[cell] = str(reason)
        return True

    def exclude_cell(self, cell):
        if not self.valid_cell(cell):
            return False
        cell = tuple(cell)
        if cell in self.completed_cells or cell in self.excluded_cells:
            return False
        self.excluded_cells.add(cell)
        self.blocked_cells.pop(cell, None)
        if cell in self.priority_queue:
            self.priority_queue.remove(cell)
        if self.current_cell == cell:
            self.current_cell = None
        return True

    @property
    def exhausted(self):
        if (self.current_cell is not None and self._eligible(self.current_cell)):
            return False
        if any(self._eligible(cell) for cell in self.priority_queue):
            return False
        return select_next_cell(self.probabilities, self.completed_cells,
                                self.excluded_cells, self.blocked_cells) is None

    @property
    def search_complete(self):
        return self.exhausted and not self.blocked_cells

    @property
    def completion_reason(self):
        if not self.exhausted:
            return None
        if self.blocked_cells:
            return "blocked_cells"
        positive_cells = {(r, c) for r, row in enumerate(self.probabilities)
                          for c, probability in enumerate(row) if probability > 0}
        if not positive_cells:
            return "no_eligible_cells"
        if positive_cells <= self.excluded_cells:
            return "all_cells_excluded"
        return "all_eligible_cells_completed"
