"""Bounded square spiral waypoints; completion describes the planned route.

Spacing is a geometric sweep setting, not a calibrated camera footprint. The
route includes the cell boundary and corners and samples every leg so obstacle
detours cannot silently jump over an entire sweep leg.
"""

import math


def square_spiral(bounds, spacing=2.0, max_step=0.5):
    """Visit a rectangular lattice from its center outward, inside ``bounds``.

    Bounds are (xmin, xmax, ymin, ymax), in Webots local meters. Every lattice
    point is visited, including all four corners. Consecutive steering goals
    are at most ``max_step`` meters apart.
    """
    xmin, xmax, ymin, ymax = bounds
    if not all(math.isfinite(value) for value in (*bounds, spacing, max_step)):
        raise ValueError("Spiral bounds and spacing must be finite.")
    if xmax <= xmin or ymax <= ymin or spacing <= 0 or max_step <= 0:
        raise ValueError("Spiral bounds, spacing and step must be positive.")
    columns = math.ceil((xmax - xmin) / spacing)
    rows = math.ceil((ymax - ymin) / spacing)
    xs = [xmin + (xmax - xmin) * index / columns for index in range(columns + 1)]
    ys = [ymin + (ymax - ymin) * index / rows for index in range(rows + 1)]
    x_index, y_index = columns // 2, rows // 2
    vertices = [[(xmin + xmax) / 2, (ymin + ymax) / 2]]
    vertices.append([xs[x_index], ys[y_index]])
    visited = 1
    length = 1
    directions = ((1, 0), (0, 1), (-1, 0), (0, -1))
    direction = 0
    total = len(xs) * len(ys)
    while visited < total:
        for _ in range(2):
            dx, dy = directions[direction % 4]
            for _ in range(length):
                x_index += dx
                y_index += dy
                if 0 <= x_index <= columns and 0 <= y_index <= rows:
                    vertices.append([xs[x_index], ys[y_index]])
                    visited += 1
            direction += 1
        length += 1

    route = [vertices[0]]
    for target in vertices[1:]:
        start = route[-1]
        distance = math.dist(start, target)
        if distance < 1e-9:
            continue
        steps = math.ceil(distance / max_step)
        for index in range(1, steps + 1):
            fraction = index / steps
            route.append([start[axis] + (target[axis] - start[axis]) * fraction
                          for axis in range(2)])
    return route


def distance_to_segment(position, start, end):
    """Distance to the required sweep leg, including its endpoints."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return math.dist(position, start)
    fraction = ((position[0] - start[0]) * dx + (position[1] - start[1]) * dy) / length_squared
    fraction = max(0.0, min(1.0, fraction))
    return math.dist(position, [start[0] + fraction * dx, start[1] + fraction * dy])
