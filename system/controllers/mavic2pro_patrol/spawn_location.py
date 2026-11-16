import random

from probability_map import WATER, world_to_cell


def random_spawn_position(area, grid):
    # The search area already changes with the mission inputs and map boundaries
    center_x, center_y = area["center"]
    x_max = area["x_min"] + area["width"]
    y_max = area["y_min"] + area["height"]

    for _ in range(1000):
        x = random.uniform(area["x_min"], x_max)
        y = random.uniform(area["y_min"], y_max)
        if (x - center_x) ** 2 + (y - center_y) ** 2 > area["radius"] ** 2:
            continue

        cell = world_to_cell(grid, x, y)
        if cell is None:
            continue
        row, col = cell
        if grid["labels"][row][col] != WATER:
            return [x, y]

    raise ValueError("Could not find a land position inside the search area.")
