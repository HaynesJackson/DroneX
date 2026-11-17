
"""Geographically accurate terrain-grid polygons for the Leaflet overlay.

Row 0 is southernmost. Cell identity is (row, col), aligned with the
probability-map arrays. Human labels put columns first (A1, B1, ...).
"""

import math


def column_label(index):
    letters = ''
    n = index + 1
    while n:
        n, digit = divmod(n - 1, 26)
        letters = chr(65 + digit) + letters
    return letters


def build_grid_cells(grid):
    from map_coordinates import MapCoordinates

    size = grid['cell_size']
    rows = grid['num_rows']
    cols = grid['num_cols']
    ox = grid['origin_x']
    oy = grid['origin_y']

    if not (isinstance(rows, int) and isinstance(cols, int)
            and not isinstance(rows, bool) and not isinstance(cols, bool)
            and 0 < rows <= 1000 and 0 < cols <= 1000
            and rows * cols <= 100000):
        raise ValueError('Invalid grid dimensions')

    if not all(
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and math.isfinite(v)
        for v in (size, ox, oy)
    ) or size <= 0:
        raise ValueError('Invalid grid origin or cell size')

    coordinates = MapCoordinates(grid['map_reference'])
    cells = []

    for row in range(rows):
        south = oy + row * size

        for col in range(cols):
            west = ox + col * size

            corners = coordinates.outline({
                'x_min': west,
                'x_max': west + size,
                'y_min': south,
                'y_max': south + size,
            })

            cells.append({
                'row': row,
                'col': col,
                'id': f'{column_label(col)}{row + 1}',
                'center_local': [
                    west + size / 2,
                    south + size / 2,
                ],
                'corners_wgs84': corners,
            })

    return {
        'cell_size': size,
        'num_rows': rows,
        'num_cols': cols,
        'row_zero': 'south',
        'cells': cells,
    }
