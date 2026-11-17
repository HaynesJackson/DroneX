"""Small adapters for the existing steering controller and Webots camera."""
import math

DEFAULT_SPEED = 0.5
MIN_SPEED = 0.5
MAX_SPEED = 3.0
DEFAULT_FOV = 45.0
MIN_FOV = 20.0
MAX_FOV = 90.0


def limit_forward_pitch(pitch, forward_speed, target_speed):
    """Scale the existing forward steering for the selected m/s, then trim error.

    The R2025a project uses linear/angular damping 0.5. In that world the
    original -1 forward disturbance cruises near 0.5 m/s; retaining -1 as an
    absolute cap made requests of 2 or 3 m/s unattainable. Use two disturbance
    units per requested m/s, with proportional velocity feedback. Yaw/waypoint
    choice, turn-only commands and obstacle override remain unchanged.
    """
    if pitch >= 0:
        return pitch
    # From hover, full high-speed effort can tip the drone before it accelerates.
    # Retain the original initial effort and increase it with measured progress.
    forward_budget = min(2.0 * target_speed, 1.0 + 2.0 * max(0.0, forward_speed))
    steering_pitch = pitch * max(1.0, forward_budget)
    speed_pitch = -forward_budget + 2.0 * (forward_speed - target_speed)
    return max(steering_pitch, max(-6.0, min(1.0, speed_pitch)))


def apply_camera_fov(camera, degrees):
    """Controller thread only. Webots Zoom ranges and setFov use radians."""
    radians = math.radians(degrees)
    if not camera.getMinFov() - 1e-6 <= radians <= camera.getMaxFov() + 1e-6:
        raise ValueError("Camera FOV is outside this world's Zoom range. Use mavic_2_pro.wbt.")
    if not math.isclose(camera.getFov(), radians, abs_tol=1e-6):
        camera.setFov(radians)
    if not math.isclose(camera.getFov(), radians, abs_tol=1e-6):
        raise ValueError("Camera did not apply the selected FOV. Check the world's Zoom node.")
