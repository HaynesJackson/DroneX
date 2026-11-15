def select_next_cell(propabilities, completed_cells, excluded_cells):
    """Selects the next best cell to searched based on the probabilitie map"""
    best_cell = None
    best_probability = 0.0
    
    for row, prob_row in enumerate(propabilities):
        for col, prob in enumerate(prob_row):
            cell = (row, col)
            if cell in completed_cells or cell in excluded_cells:
                continue
            if prob > best_probability:
                best_probability = prob
                best_cell = cell
                
    return best_cell