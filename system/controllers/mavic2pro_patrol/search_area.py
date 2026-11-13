"""Search area for KR-03 (#100).
Finds the area where the missing person could be."""

from mission_config import search_area_bounds


def get_walk_speed(person, weather):
    """How many meters per minute the person can walk."""
    # normal speed: adults walk faster than kids or older people
    if person["age_group"] == "adult":
        speed = 67
    elif person["age_group"] == "child" or person["age_group"] == "elderly":
        speed = 33
    else:
        speed = 50

    # slower if they can't move well
    if person["mobility"] == "low":
        speed = speed * 0.5
    elif person["mobility"] == "medium":
        speed = speed * 0.8

    # slower in bad weather
    if weather == "rain":
        speed = speed * 0.7
    elif weather == "snow":
        speed = speed * 0.5

    return speed


def make_search_area(mission):
    """Make a search area around the last known position."""
    x, y = mission["last_known_position"]
    minutes = mission["minutes_since_seen"]
    weather = mission["weather"]["since_disappearance"]

    # how far they could have walked
    speed = get_walk_speed(mission["person"], weather)
    radius = speed * minutes

    # always search at least 20 meters around
    if radius < 20:
        radius = 20

    # make a box around the circle, but keep it inside the map
    # Use the same map edges as the probability cells and mission setup.
    x_min, x_max, y_min, y_max = search_area_bounds()
    x_min = max(x_min, x - radius)
    x_max = min(x_max, x + radius)
    y_min = max(y_min, y - radius)
    y_max = min(y_max, y + radius)

    return {
        "center": [x, y],
        "radius": round(radius, 1),
        "x_min": x_min,
        "y_min": y_min,
        "width": x_max - x_min,
        "height": y_max - y_min,
    }
