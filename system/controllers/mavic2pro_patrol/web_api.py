"""Contains anything relating to the operator control interface. This handles serving the UI, as well as being the REST API interface for interacting with the Mavic object"""


import time
import math
import logging
import gzip
from urllib.parse import unquote, urlsplit
from uuid import uuid4

from flask import Flask, Response, jsonify, request, render_template
from flask_cors import CORS
from drone import Mavic
from drone_state import MissionState
from mission_config import MissionConfig, DEFAULTS
from probability_map import build_from_mission, cells_for_drawing, load_grid, GRID_PATH
from map_coordinates import MapCoordinates, map_geometry, get_map_coordinates
from grid_cells import build_grid_cells
from pyproj.exceptions import ProjError


from search_area import make_search_area
from coverage_grid import CoverageGrid
from mission_log import MissionLog
import mission_archive
from commands import selected_cell_issue, selection_batch_blocked
from commands import (COMMANDS, INTERRUPT_COMMANDS, MODIFIER_COMMANDS, BLOCKED_MESSAGE,
                      interrupt_blocked, record_guidance)

# Flask
app = Flask(__name__)
# Reports and evidence are available to the local dashboard on the same origin.
CORS(app, resources={r"^/(?!mission-history(?:/|$)).*$": {"origins": "*"}})

robot: None | Mavic = None
controller_instance_id = uuid4().hex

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
    return compress_response(app.make_response(render_template('index.html')))

def mission_points(configuration, recorded):
    """Retain local coordinates for inspecting the geographic markers."""
    mission = configuration or {}
    points = {
        "last_known": mission.get("last_known_position"),
        "configured_launch": (mission.get("drone") or {}).get("start_position"),
        **recorded,
    }
    return {
        name: position for name, position in points.items()
        if isinstance(position, (list, tuple)) and len(position) >= 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                and math.isfinite(v) for v in position[:2])
    }


def mission_locations(points, coordinates=None):
    """Convert verified local coordinates with the existing world reference."""
    locations = {}
    try:
        coordinates = coordinates or get_map_coordinates()
        for name, position in points.items():
            point = coordinates.to_latlon(*position[:2])
            if all(math.isfinite(v) for v in point) and abs(point[0]) <= 90 and abs(point[1]) <= 180:
                locations[name] = point
    except (OSError, ValueError, KeyError, TypeError, ProjError):
        pass
    return locations


@app.route("/state", methods=["GET"])
def get_state():
    """Return the current drone state as JSON."""
    robot = get_robot()
    data = robot.state.to_dict()
    data["controller_instance_id"] = controller_instance_id
    log = getattr(robot, "mission_log", None)
    data["run_id"] = None if data["mission_state"] == "idle" or log is None else log.run_id
    data["mission_elapsed_seconds"] = None if log is None else log.elapsed_seconds
    data["detection_confidence"] = getattr(robot.state, "detection_confidence", None)
    data["mission_events"] = [] if log is None else list(log.events)
    configuration = getattr(log, "configuration", None)
    recorded = {
        "takeoff": getattr(robot, "home", None),
        "detection": getattr(robot.state, "detection_location", None),
    }
    if data["mission_state"] == "ended" and getattr(log, "terminal", None):
        configuration = log.terminal["configuration"]
        recorded = log.terminal["local_locations"]
    points = mission_points(configuration, recorded) if data["run_id"] else {}
    data["mission_locations_local"] = points
    data["mission_locations"] = mission_locations(points) if points else {}

    plan = getattr(robot, "search_plan", None)
    # Keep the pending queue visible even while another task (such as an
    # investigation interrupt) is running instead of probability search.
    data["search_complete"] = getattr(plan, "search_complete", None)
    data["search_exhausted"] = getattr(plan, "exhausted", None)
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
    progress = data.get("current_task_progress") or {}
    data["investigation"] = None
    if data["mission_state"] == "investigating" and data.get("current_task") == "investigate":
        radius = progress.get("radius")
        center = mission_points({}, {"center": progress.get("center")}).get("center")
        if center and isinstance(radius, (int, float)) and not isinstance(radius, bool) and math.isfinite(radius) and radius > 0:
            data["investigation"] = {"center_local": center, "radius": radius,
                                     "center_wgs84": mission_locations({"center": center}).get("center")}
    terminal = getattr(log, "terminal", None)
    data["completion"] = {key: terminal.get(key) for key in ("coverage_percent", "completed_cells")} if (
        terminal and data["mission_state"] == "ended") else None
    if terminal and data["mission_state"] == "ended":
        data["archive_status"] = getattr(log, "archive_status", None)
    response = jsonify(data)
    response.headers["Cache-Control"] = "no-store"
    return response


def compress_response(response):
    """Keep the dashboard and its large geographic responses small in transit."""
    response.vary.add("Accept-Encoding")
    if request.accept_encodings["gzip"] > 0:
        response.set_data(gzip.compress(response.get_data(), compresslevel=3))
        response.headers["Content-Encoding"] = "gzip"
    return response


@app.route("/grid_cells", methods=["GET"])
def get_grid_cells():
    """Return exact geographic polygons for all terrain cells."""
    try:
        response = jsonify(build_grid_cells(load_grid(GRID_PATH)))
        response.headers["Cache-Control"] = "no-store"
        return compress_response(response)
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
    start = control_for(drone)
    with start.lock:
        return admit_command(drone, start, command)


def admit_command(drone, start, command):
    if start.pending:
        return jsonify(status="rejected", error="Mission start is pending; wait for the controller."), 409
    state = drone.state.mission_state
    if state in (MissionState.IDLE, MissionState.READY):
        if command["type"] in INTERRUPT_COMMANDS:
            return jsonify(status="rejected", error="Navigation requires a started mission."), 409
        if command["type"] in MODIFIER_COMMANDS:
            return jsonify(status="rejected", error="Search guidance requires a started mission."), 409
    if state == MissionState.ENDED or start.reload_request is not None:
        return jsonify(status="rejected", error="This mission has ended."), 409
    run_id = getattr(getattr(drone, "mission_log", None), "run_id", None)
    if "run_id" in command and (not isinstance(command["run_id"], str) or command["run_id"] != run_id):
        return jsonify(status="rejected", error="The command belongs to a different mission run."), 409
    if command["type"] in ("confirm_detection", "reject_detection"):
        params = command["params"]
        detection_id = getattr(drone.state, "detection_id", 0)
        if "detection_id" in params and (params["detection_id"] != detection_id or not drone.state.detection_pending):
            return jsonify(status="rejected", error="The reviewed detection is no longer pending."), 409
        if not drone.state.detection_pending:
            return jsonify(status="rejected", error="no detection is pending"), 400
        # Legacy clients omit the identity. Pin their decision to the evidence present at admission.
        params.setdefault("detection_id", detection_id)
        if run_id is not None:
            command.setdefault("run_id", run_id)

    if "selection_batch" in command:
        if command["selection_batch"] is not True or command["type"] != "exclude_cell" or not command.get("run_id"):
            return jsonify(status="rejected", error="A selected cell exclusion requires the current run."), 400
        if selection_batch_blocked(drone):
            return jsonify(status="rejected", error="Area exclusion blocked by the current mission state."), 409
        issue = selected_cell_issue(drone, command["params"]["cell"])
        if issue:
            return jsonify(status="rejected", error=issue), 409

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


@app.post("/mission/reload")
def reload_world():
    origin = request.host_url.rstrip("/")
    if (urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1")
            or request.headers.get("Origin", origin) != origin):
        return jsonify(error="Reload must be requested from the local dashboard."), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error="Reload requires a mission and controller identity."), 400
    robot = get_robot()
    control = control_for(robot)
    with control.lock:
        log = getattr(robot, "mission_log", None)
        if (robot.state.mission_state != MissionState.ENDED or control.pending
                or not log or not log.terminal or log.archive_status != "saved"
                or data.get("run_id") != log.run_id or data.get("controller_instance_id") != controller_instance_id):
            return jsonify(error="Only the current saved, completed mission may reload the world."), 409
        if control.reload_request is not None:
            return jsonify(status="accepted", reload_id=control.reload_request["id"]), 202
        try:
            mission_archive.read_record(log.run_id)
        except (OSError, ValueError, RecursionError):
            log.archive_status = "failed"
            return jsonify(archive_status="failed",
                           error="The saved report could not be verified. Retry saving before reloading."), 409
        control.reload_request = {"op": "dronex_reload_v1", "id": uuid4().hex, "run_id": log.run_id}
        control.reload_deadline = time.monotonic() + 30
        return jsonify(status="accepted", reload_id=control.reload_request["id"]), 202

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
    log = getattr(robot, "mission_log", None)
    return jsonify({
        "mission_state": robot.state.mission_state.value,
        "mission": (log.configuration if getattr(log, "configuration", None) is not None
                    else robot.mission.to_dict()),
        "defaults": DEFAULTS,
        "run_id": None if robot.state.mission_state == MissionState.IDLE or log is None else log.run_id,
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
    robot.state.active_guidance = []   # modifiers belong to one mission
    robot.state.last_guidance = None
    # start a new mission log for the results page (#103)
    mission_name = unquote(request.headers.get("X-DroneX-Mission-Name", "")).strip()[:80]
    robot.mission_log = MissionLog(candidate.to_dict(), mission_name)
    robot.state.mission_state = MissionState.READY

    return jsonify(status="accepted", mission_state="ready", mission=candidate.to_dict(),
                   run_id=robot.mission_log.run_id)


@app.route("/probability_map", methods=["GET"])
def get_probability_map():
    """Return the current probability map, or 404 if no mission has been submitted."""
    robot = get_robot()
    if robot.probability_grid is None:
        return jsonify({"status": "not_ready"}), 404
    return jsonify(robot.probability_grid)

def present_results(log, snapshot, state, coordinates=None):
    results = dict(snapshot)
    results["mission_state"] = state
    results["run_id"] = log.run_id
    results["mission_name"] = getattr(log, "mission_name", "")
    results["started_at"] = getattr(log, "started_at", None)
    results["completed_at"] = getattr(log, "completed_at", None)
    results["duration_seconds"] = getattr(log, "elapsed_seconds", None)
    results["path_wgs84"] = None
    points = mission_points(results["configuration"], results.pop("local_locations"))
    results["mission_locations_local"] = points
    results["mission_locations"] = mission_locations(points, coordinates)
    path = results["path"] = list(results["path"])
    if not path:
        results["path_wgs84"] = []
    else:
        try:
            coordinates = coordinates or get_map_coordinates()
            results["path_wgs84"] = [coordinates.to_latlon(*point) for point in path]
        except (OSError, ValueError, KeyError, TypeError, ProjError):
            pass
    return results


def archive_terminal(log):
    """Persist the frozen Ended report. A failed write is retryable while the controller lives."""
    with log.archive_lock:
        if log.archive_status == "saved":
            return True
        try:
            if log.archive_report is None:
                source = load_grid(GRID_PATH)
                coordinates = MapCoordinates(source["map_reference"])
                report = present_results(log, log.terminal, "ended", coordinates)
                if (report["path_wgs84"] is None
                        or report["mission_locations"].keys() != report["mission_locations_local"].keys()):
                    raise ValueError("Mission coordinates could not be archived")
                report["grid"] = build_grid_cells(source)
                report["map_reference"] = source["map_reference"]
                report["terrain_outline"] = coordinates.outline(source["terrain_bounds"])
                report["display_name"] = log.mission_name or f"Search mission {log.run_id[:8]}"
                report["evidence_available"] = bool(log.confirmed_jpeg and report["confirmed_detection"])
                log.archive_report = report
            jpeg = log.confirmed_jpeg if log.archive_report["evidence_available"] else None
            mission_archive.save_record(log.archive_report, jpeg)
        except (OSError, ValueError, KeyError, TypeError, ProjError) as error:
            app.logger.error("Could not archive mission %s: %s", log.run_id, error)
            log.archive_status = "failed"
            return False
        log.archive_status = "saved"
        return True


@app.route("/results", methods=["GET"])
def get_results():
    """Send the mission results to the UI (#103)."""
    robot = get_robot()
    if robot.home is None:
        return jsonify({"status": "no mission yet"})
    log = robot.mission_log
    state = robot.state.mission_state.value
    archived = getattr(log, "archive_report", None)
    if state == "ended" and archived:
        # The current report has the existing map endpoints. Only archived review
        # needs to download the frozen grid geometry in the report itself.
        results = {key: value for key, value in archived.items() if key not in ("grid", "terrain_outline")}
    else:
        results = present_results(log, log.terminal or log.capture_report(robot), state)
    response = jsonify({**results, "archive_status": getattr(log, "archive_status", None)})
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/mission-history")
def mission_history():
    before = request.args.get("before")
    try:
        boundary = mission_archive.read_record(before)["report"] if before is not None else None
    except (FileNotFoundError, ValueError, RecursionError):
        return jsonify(error="History changed. Refresh from the first page."), 400
    except OSError:
        return jsonify(error="Mission history storage is unavailable."), 503
    try:
        reports, more, skipped = mission_archive.list_reports(boundary)
    except OSError:
        return jsonify(error="Mission history storage is unavailable."), 503
    response = jsonify(reports=reports, more=more, skipped=skipped)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/mission-history/<run_id>")
@app.route("/mission-history/<run_id>/snapshot")
def archived_mission(run_id):
    try:
        record = mission_archive.read_record(run_id)
        if request.path.endswith("/snapshot"):
            jpeg = mission_archive.evidence_bytes(record, request.args.get("id"))
            if jpeg is None:
                return Response(status=404, headers={"Cache-Control": "no-store"})
            return Response(jpeg, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
    except FileNotFoundError:
        return jsonify(error="Archived mission not found."), 404
    except (ValueError, RecursionError):
        return jsonify(error="This archived report cannot be read."), 422
    except OSError:
        return jsonify(error="Mission history storage is unavailable."), 503
    try:
        report = mission_archive.display_report(record["report"])
    except OSError:
        return jsonify(error="Mission history storage is unavailable."), 503
    response = jsonify(report)
    response.headers["Cache-Control"] = "no-store"
    return compress_response(response)


@app.route("/mission-history/<run_id>/retry", methods=["POST"])
def retry_archive(run_id):
    robot = get_robot()
    log = getattr(robot, "mission_log", None)
    if (robot.state.mission_state != MissionState.ENDED or not log
            or log.run_id != run_id or not getattr(log, "terminal", None)):
        return jsonify(error="Only the current completed mission can be saved again."), 409
    if not archive_terminal(log):
        return jsonify(error="The report could not be saved. Check local storage and retry before reloading Webots."), 503
    return jsonify(run_id=run_id, archive_status="saved")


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
    return compress_response(jsonify({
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
    }))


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
    robot = get_robot()
    state = robot.state
    detection_id = state.detection_id
    run_id = getattr(getattr(robot, "mission_log", None), "run_id", None)
    expected = request.args.get("id")
    expected_run = request.args.get("run_id")
    identified = expected is not None or expected_run is not None
    jpg = state.detection_jpg
    log = getattr(robot, "mission_log", None)
    if state.mission_state == MissionState.ENDED and expected is not None and expected_run is not None:
        retained = getattr(log, "confirmed_detection", None)
        if not retained or expected != str(retained["id"]) or expected_run != run_id:
            return Response(status=404, headers={"Cache-Control": "no-store"})
        return Response(log.confirmed_jpeg, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
    if ((expected is not None and expected != str(detection_id))
            or (expected_run is not None and expected_run != run_id)
            or (identified and (state.detection_id != detection_id
                or not (state.detection_pending or state.mission_state == MissionState.FOUND
                        or (state.mission_state == MissionState.ENDED and state.end_reason == "person found"))))):
        return Response(status=404, headers={"Cache-Control": "no-store"})
    if jpg is None:
        return Response(status=404, headers={"Cache-Control": "no-store"})
    return Response(jpg, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})


from mission_start import control_for, install_start
install_start(app, get_robot)


def run_server():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    app.run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
