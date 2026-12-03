"""Contains anything relating to the operator control interface. This handles serving the UI, as well as being the REST API interface for interacting with the Mavic object"""


import time
import math

from flask import Flask, Response, jsonify, request, render_template
from flask_cors import CORS
from drone import Mavic
from drone_state import MissionState
from mission_config import MissionConfig, DEFAULTS
from probability_map import build_from_mission, cells_for_drawing, load_grid, GRID_PATH
from map_coordinates import map_geometry, get_map_coordinates
from grid_cells import build_grid_cells
from pyproj.exceptions import ProjError


from search_area import make_search_area
from coverage_grid import CoverageGrid
from mission_log import MissionLog
from commands import (COMMANDS, INTERRUPT_COMMANDS, BLOCKED_MESSAGE,
                      interrupt_blocked, record_guidance)

# Flask
app = Flask(__name__)
CORS(app)

robot: None | Mavic = None

def get_robot() -> Mavic:
    if robot is None:
        raise RuntimeError("Robot not initialized")
    return robot

def init(robot_instance):
    global robot
    robot = robot_instance


def validate_command(command):
    """Check a command body before it reaches the controller.
    Returns an error message string, or None if the command is valid."""
    if not isinstance(command, dict):
        return "body must be a JSON object"

    if "type" not in command:
        return "missing required field 'type'"

    command_type = command["type"]
    if not isinstance(command_type, str):
        return "type must be a string naming a known command type"

    definition = COMMANDS.get(command_type)
    if definition is None:
        return f"unknown command type: {command_type!r}"

    if "params" not in command:
        return "missing required field 'params'"

    params = command["params"]
    if not isinstance(params, dict):
        return "params must be an object"

    return definition.validate_params(params)


# serving webUI control plane handler
@app.route("/", methods=["GET"])
def handle_ui():
    """Returns the web UI in ~/system/index.html"""
    return render_template('index.html')

@app.route("/state", methods=["GET"])
def get_state():
    """Return the current drone state as JSON."""
    robot = get_robot()
    data = robot.state.to_dict()

    plan = getattr(robot, "search_plan", None)
    # Keep the pending queue visible even while another task (such as an
    # investigation interrupt) is running instead of probability search.
    data["prioritized_cells"] = plan.prioritized_cells if plan is not None else []
    data["excluded_cells"] = (
        [list(cell) for cell in sorted(plan.excluded_cells)] if plan is not None else []
    )
    data["completed_cells"] = (
        [list(cell) for cell in sorted(plan.completed_cells)] if plan is not None else []
    )
    data["blocked_cells"] = (
        [list(cell) for cell in sorted(plan.blocked_cells)] if plan is not None else []
    )
    current_cell = plan.current_cell if plan is not None else None
    data["search_target_cell"] = list(current_cell) if current_cell is not None else None

    data["position_wgs84"] = None
    position = data.get("position")
    if (data.get("position_valid", False) and isinstance(position, (list, tuple))
            and len(position) == 3 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                for v in position)):
        try:
            point = get_map_coordinates().to_latlon(position[0], position[1])
            if (all(math.isfinite(v) for v in point)
                    and -90 <= point[0] <= 90 and -180 <= point[1] <= 180):
                data["position_wgs84"] = point
        except (OSError, ValueError, KeyError, TypeError, ProjError):
            pass  # Telemetry remains usable while the map supervisor recovers.
    response = jsonify(data)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/grid_cells", methods=["GET"])
def get_grid_cells():
    """Return exact geographic polygons for all terrain cells."""
    try:
        response = jsonify(build_grid_cells(load_grid(GRID_PATH)))
        response.headers["Cache-Control"] = "no-store"
        return response
    except (OSError, ValueError, KeyError, TypeError, ProjError):
        return jsonify(
            error="Grid geometry unavailable. Check Webots terrain data."
        ), 503

@app.route("/map_geometry", methods=["GET"])
def get_map_geometry():
    """Send the terrain and search grid outlines to the UI."""
    try:
        return jsonify(map_geometry(load_grid(GRID_PATH)))
    except (OSError, ValueError, KeyError, TypeError, ProjError):
        return jsonify({
            "error": "Map coordinates did not load correctly. Please reload Webots to update the map."
        }), 503


@app.route("/camera/stream", methods=["GET"])
def camera_stream():
    """Stream the latest camera JPEG frames as an MJPEG response."""
    def frames():
        while True:
            detector = get_robot().person_detector
            fps, enabled = detector.stream_settings()
            frame = detector.latest_jpeg()
            if enabled and frame is not None:
                yield (b"--frame\r\n"
                       b"Content-Type: image/jpeg\r\n"
                       b"Cache-Control: no-store\r\n\r\n" + frame + b"\r\n")
            time.sleep(1.0 / fps if enabled else 0.25)

    return Response(
        frames(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@app.route("/camera/settings", methods=["GET", "POST"])
def camera_settings():
    """Read or update camera preview settings."""
    detector = get_robot().person_detector
    if request.method == "GET":
        fps, enabled = detector.stream_settings()
        return jsonify({"fps": fps, "enabled": enabled})

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"status": "rejected", "error": "body must be a JSON object"}), 400
    fps, enabled = detector.stream_settings()
    try:
        detector.set_stream_settings(payload.get("fps", fps), payload.get("enabled", enabled))
    except ValueError as error:
        return jsonify({"status": "rejected", "error": str(error)}), 400
    fps, enabled = detector.stream_settings()
    return jsonify({"status": "accepted", "fps": fps, "enabled": enabled})

@app.route("/command", methods=["POST"])
def post_command():
    command = request.get_json(silent=True)
    error = validate_command(command)
    if error:
        return jsonify({"status": "rejected", "error": error}), 400

    drone = get_robot()
    if (command["type"] in ("confirm_detection", "reject_detection")
            and not drone.state.detection_pending):
        return jsonify({"status": "rejected", "error": "no detection is pending"}), 400

    # One command slot: never overwrite a command the drone hasn't picked up yet
    if drone.pending_command is not None:
        return jsonify(status="rejected", error="The previous command is still being delivered; try again."), 409

    if command["type"] in INTERRUPT_COMMANDS and interrupt_blocked(drone):
        return jsonify(status="rejected", error=BLOCKED_MESSAGE), 409

    drone.state.last_command_id += 1
    command["command_id"] = drone.state.last_command_id
    record_guidance(drone, command, "received", None, "Received, waiting for the drone.")
    drone.pending_command = command
    return jsonify({"status": "accepted", "command_id": drone.state.last_command_id})

@app.route("/coverage", methods=["GET"])
def get_coverage():
    """Send the coverage grid to the UI."""
    r = get_robot()
    x, y, _ = r.state.position
    data = r.coverage.to_dict()
    data["nearest_unseen"] = r.coverage.nearest_unseen(x, y)
    return jsonify(data)

@app.route("/mission", methods=["GET"])
def get_mission():
    """Return the current mission data and mission state."""
    robot = get_robot()
    return jsonify({
        "mission_state": robot.state.mission_state.value,
        "mission": robot.mission.to_dict(),
        "defaults": DEFAULTS,
    })


@app.route("/mission", methods=["POST"])
def post_mission():
    """Submit mission data. On success the mission becomes ready."""
    robot = get_robot()

    # Rejects the request if the mission has already started
    if robot.state.mission_state not in (MissionState.IDLE, MissionState.READY):
        return jsonify({
            "status": "rejected",
            "errors": [{"field": None, "message": "mission can only be changed before it starts"}],
        }), 409

    # Reads the JSON body (empty means use defaults)
    if not request.data:
        incoming = {}
    else:
        incoming = request.get_json(silent=True)
        if not isinstance(incoming, dict):
            return jsonify({
                "status": "rejected",
                "errors": [{"field": None, "message": "body must be a JSON object"}],
            }), 400

    candidate = MissionConfig()
    errors = candidate.submit(incoming)
    if errors:
        return jsonify({"status": "rejected", "errors": errors}), 400

    # Device capabilities are cached on the controller thread, never read via Flask.
    camera_limits = getattr(robot, "camera_fov_limits", None)
    selected_fov = math.radians(candidate.to_dict()["drone"]["camera_fov_degrees"])
    if camera_limits is not None and not camera_limits[0] - 1e-6 <= selected_fov <= camera_limits[1] + 1e-6:
        return jsonify(status="rejected", errors=[{
            "field": "drone.camera_fov_degrees",
            "message": "outside this camera's supported Zoom range; use mavic_2_pro.wbt"
        }]), 400

    # Stage everything before changing the accepted mission or its derived state.
    try:
        probability_grid = build_from_mission(candidate.to_dict())
        waypoints_wgs84 = probability_grid.pop("cell_waypoints")
        waypoints_local = probability_grid.pop("cell_waypoints_local")
        area = make_search_area(candidate.to_dict())
        coverage = CoverageGrid(area["x_min"], area["y_min"], area["width"], area["height"], cell_size=2)
    except ValueError as error:
        return jsonify(status="rejected", errors=[{
            "field": "last_known_position", "message": str(error)
        }]), 400
    except (OSError, KeyError, TypeError, ProjError):
        return jsonify(status="rejected", errors=[{
            "field": "terrain", "message": "terrain map unavailable; reload Webots and try again"
        }]), 503

    robot.mission = candidate
    robot.probability_grid = probability_grid
    robot.cell_waypoints_wgs84 = waypoints_wgs84
    robot.cell_waypoints = waypoints_local
    robot.search_area = area
    robot.coverage = coverage
    robot.state.mission_state = MissionState.READY
    robot.state.active_guidance = []   # modifiers belong to one mission

    # make the search area from the mission info (#100)
    area = make_search_area(robot.mission.to_dict())
    robot.search_area = area

    # make a new coverage grid that covers the search area
    robot.coverage = CoverageGrid(area["x_min"], area["y_min"], area["width"], area["height"], cell_size=2)
    # start a new mission log for the results page (#103)
    robot.mission_log = MissionLog()
    
    return jsonify({"status": "accepted", "mission_state": robot.state.mission_state.value})


@app.route("/probability_map", methods=["GET"])
def get_probability_map():
    """Return the current probability map, or 404 if no mission has been submitted."""
    robot = get_robot()
    if robot.probability_grid is None:
        return jsonify({"status": "not_ready"}), 404
    return jsonify(robot.probability_grid)

@app.route("/results", methods=["GET"])
def get_results():
    """Send the mission results to the UI (#103)."""
    robot = get_robot()

    # no mission started yet, so nothing to show
    if robot.home is None:
        return jsonify({"status": "no mission yet"})

    return jsonify(robot.mission_log.to_dict(robot.state, robot.coverage))


@app.route("/cell_waypoints", methods=["GET"])
def get_cell_waypoints():
    """Return the saved center point for every terrain cell."""
    robot = get_robot()
    if robot.cell_waypoints is None or robot.probability_grid is None:
        return jsonify({"status": "not_ready"}), 404
    search_cells = cells_for_drawing(
        load_grid(GRID_PATH), robot.probability_grid["probabilities"]
    )
    for cell in search_cells:
        cell["navigation_center"] = robot.cell_waypoints[cell["row"]][cell["col"]]
    return jsonify({
        "coordinate_system": "WGS84",
        "coordinate_order": ["latitude", "longitude"],
        "cell_size": robot.probability_grid["cell_size"],
        "num_rows": robot.probability_grid["num_rows"],
        "num_cols": robot.probability_grid["num_cols"],
        "cell_waypoints": robot.cell_waypoints_wgs84,
        "search_cells": search_cells,
        "navigation_coordinate_system": "Webots ENU meters",
        "navigation_coordinate_order": ["x", "y"],
        "navigation_cell_waypoints": robot.cell_waypoints,
    })


@app.route("/search_area", methods=["GET"])
def get_search_area():
    """Send the search area to the UI."""
    robot = get_robot()

    # if no mission yet, there is no search area
    if robot.search_area is None:
        return jsonify({"status": "no mission yet"})

    return jsonify(robot.search_area)

@app.route("/detection/snapshot")
def snapshot():
    jpg = get_robot().state.detection_jpg
    if jpg is None:
        return "", 404
    return Response(jpg, mimetype="image/jpeg")


from mission_start import install_start
install_start(app, get_robot)


def run_server():
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
