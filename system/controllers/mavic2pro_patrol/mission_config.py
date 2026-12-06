"""Holds the mission the operator set up, and checks it before it is accepted."""


import copy
import math
from typing import Any, TypedDict
from probability_map import load_grid, GRID_PATH
from drone_characteristics import DEFAULT_SPEED, MIN_SPEED, MAX_SPEED, DEFAULT_FOV, MIN_FOV, MAX_FOV

class ValidationError(TypedDict):
    field: str
    message: str


# Nested JSON-like data, shape matches DEFAULTS below
Mission = dict[str, Any]

def search_area_bounds():
    """Read the search area edges from the terrain grid written by map_supervisor."""
    grid = load_grid(GRID_PATH)
    x_min = grid["origin_x"]
    y_min = grid["origin_y"]
    x_max = x_min + grid["num_cols"] * grid["cell_size"]
    y_max = y_min + grid["num_rows"] * grid["cell_size"]
    return x_min, x_max, y_min, y_max

LAUNCH_PAD = [0.0, 0.0]

# Every field and its default
DEFAULTS = {
    "last_known_position": [0.0, 0.0],
    "minutes_since_seen": 0,
    "person": {
        "age_group": "unknown",
        "mobility": "unknown",
        "physical_condition": "unknown",
        "mobility_limitations": "unknown",
        "familiar_with_area": "unknown",
        "possible_destinations": [],
        "notes": "",
    },
    "weather": {
        "since_disappearance": "clear",
        "current": "clear",
    },
    "drone": {
        "start_position": LAUNCH_PAD,
        "max_flight_minutes": 30.0, # Operator configuration (Stakeholder doc)
        "detection_range": 20.0,  # TODO: real default
        "speed_mps": DEFAULT_SPEED,
        "camera_fov_degrees": DEFAULT_FOV,
    },
}

# Fields that must be one of a fixed set of words
CHOICES = {
    ("person", "age_group"): ["child", "adult", "elderly", "unknown"],
    ("person", "mobility"): ["low", "medium", "high", "unknown"],  # How well they can move right now
    ("person", "physical_condition"): ["good", "fair", "poor", "unknown"], # overall health and stamina
    ("person", "mobility_limitations"): ["none", "minor", "severe", "unknown"],
    ("person", "familiar_with_area"): ["yes", "no", "unknown"],
    ("weather", "since_disappearance"): ["clear", "rain", "snow"],
    ("weather", "current"): ["clear", "rain", "fog", "wind"],
}


def is_number(value: object) -> bool:
    # True/False count as ints in Python
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    # Reject NaN and infinity
    return isinstance(value, float) and math.isfinite(value)


def is_position(value: object, bounds) -> bool:
    """True if value is [x, y] inside the search area."""
    # Must be a list of exactly two items
    if not isinstance(value, list):
        return False
    if len(value) != 2:
        return False

    x = value[0]
    y = value[1]

    # Both must be real numbers
    if not is_number(x):
        return False
    if not is_number(y):
        return False

    x_min = bounds[0]
    x_max = bounds[1]
    y_min = bounds[2]
    y_max = bounds[3]

    # Must be inside the search area on both axes
    # The upper edge belongs outside the grid, not to its last cell.
    if x < x_min or x >= x_max:
        return False
    if y < y_min or y >= y_max:
        return False

    return True


def merge_with_defaults(incoming: dict[str, Any]) -> tuple[Mission, list[ValidationError]]:
    """
    Start from a fresh copy of DEFAULTS and lay the operator's fields on top.
    Returns (mission, errors). Unknown field names count as errors.
    """
    mission = copy.deepcopy(DEFAULTS)
    errors: list[ValidationError] = []

    for key, value in incoming.items():
        if key not in mission:
            errors.append({"field": key, "message": "unknown field"})
            continue

        default_value = mission[key]

        # Groups like "person" must be objects, and only known sub-fields are allowed
        if isinstance(default_value, dict):
            if not isinstance(value, dict):
                errors.append({"field": key, "message": "must be an object"})
                continue
            for sub_key, sub_value in value.items():
                if sub_key not in default_value:
                    errors.append({"field": f"{key}.{sub_key}", "message": "unknown field"})
                else:
                    default_value[sub_key] = sub_value
        else:
            mission[key] = value

    return mission, errors


def validate(mission: Mission, bounds=None) -> list[ValidationError]:
    """Check every field. Returns a list with one error per bad field."""
    errors: list[ValidationError] = []

    try:
        bounds = search_area_bounds() if bounds is None else bounds
    except FileNotFoundError:
        return [{"field": "terrain", "message": "terrain map not loaded yet, try again"}]

    def add_error(field: str, message: str) -> None:
        errors.append({"field": field, "message": message})

    if not is_position(mission["last_known_position"], bounds):
        add_error("last_known_position", "must be [x, y] within the search area")

    minutes = mission["minutes_since_seen"]
    if not is_number(minutes) or minutes < 0:
        add_error("minutes_since_seen", "must be a number 0 or greater")

    for (group, name), allowed in CHOICES.items():
        if mission[group][name] not in allowed:
            add_error(f"{group}.{name}", f"must be one of {allowed}")

    destinations = mission["person"]["possible_destinations"]
    if not isinstance(destinations, list) or not all(is_position(d, bounds) for d in destinations):
        add_error("person.possible_destinations", "must be a list of [x, y] within the search area")

    if not isinstance(mission["person"]["notes"], str):
        add_error("person.notes", "must be text")

    drone = mission["drone"]
    if not is_position(drone["start_position"], bounds):
        add_error("drone.start_position", "must be [x, y] within the search area")

    for name in ["max_flight_minutes", "detection_range"]:
        value = drone[name]
        if not is_number(value) or value <= 0:
            add_error(f"drone.{name}", "must be a number greater than 0")

    for name, minimum, maximum, units in (
            ("speed_mps", MIN_SPEED, MAX_SPEED, "m/s"),
            ("camera_fov_degrees", MIN_FOV, MAX_FOV, "degrees")):
        value = drone[name]
        if not is_number(value) or not minimum <= value <= maximum:
            add_error(f"drone.{name}", f"must be a finite number from {minimum:g} to {maximum:g} {units}")

    return errors

class MissionConfig:
    def __init__(self) -> None:
        self.data: Mission = copy.deepcopy(DEFAULTS)

    def submit(self, incoming: dict[str, Any]) -> list[ValidationError]:
        """
        Try to replace the mission with the operator's data.
        Returns a list of errors. Empty list means it was accepted.
        On any error, the old mission is kept unchanged.
        """
        candidate, errors = merge_with_defaults(incoming)

        # Candidate always has the default shape, so values can always be checked
        errors = errors + validate(candidate)

        if not errors:
            self.data = candidate
        return errors

    def to_dict(self) -> Mission:
        return self.data


if __name__ == "__main__":
    config = MissionConfig()
    print("Inside: ", config.submit({"last_known_position": [150.0, -180.0]}))
    print("Outside:", config.submit({"last_known_position": [300.0, 0.0]}))
