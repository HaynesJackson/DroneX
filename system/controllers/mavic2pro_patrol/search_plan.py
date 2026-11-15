def select_next_cell(probabilities, completed_cells, excluded_cells):
    # Selects the next best cell to search based on the probability map
    best_cell = None
    best_probability = 0.0

    for row, prob_row in enumerate(probabilities):
        for col, prob in enumerate(prob_row):
            cell = (row, col)
            if cell in completed_cells or cell in excluded_cells:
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

    def get_next_cell(self):
        # Keeps the current target until completed or excluded
        if (self.current_cell is not None
            and self.current_cell not in self.completed_cells
            and self.current_cell not in self.excluded_cells):
            return self.current_cell
        self.current_cell = select_next_cell(self.probabilities, self.completed_cells, self.excluded_cells)
        return self.current_cell

    def complete_current_cell(self):
        if (self.current_cell is not None
            and self.current_cell not in self.excluded_cells):
            self.completed_cells.add(self.current_cell)
        self.current_cell = None

    def exclude_cell(self, cell):
        self.excluded_cells.add(cell)
        if self.current_cell == cell:
            self.current_cell = None
