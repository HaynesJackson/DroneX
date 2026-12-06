"""
Operator commands. Each command type maps to a handler taking (drone, params).

A handler may push a task, pop the stack, change state, or do nothing.

To add a command, add its handler, parameter validator, and one entry to
COMMANDS. The HTTP API uses the same registry to validate and dispatch commands.
"""

from dataclasses import dataclass
import math
from typing import Callable, TYPE_CHECKING

from drone_state import MissionState
from tasks import TransitTask, InvestigateTask

if TYPE_CHECKING:
    from drone import Mavic


PLAN_UPDATED = "plan_updated"
NO_CHANGE = "no_change"
FAILED = "failed"


def _fmt_xy(xy):
    return f"({xy[0]:g}, {xy[1]:g})"


INTERRUPT_COMMANDS = ("transit", "investigate")
# A new interrupt may not pause these tasks
BLOCKING_TASKS = ("transit", "investigate", "return_home")
BLOCKED_MESSAGE = "Interrupt not applied: another interrupt, return home, or detection decision is active."


def interrupt_blocked(drone):
    """True if a new interrupt must be refused right now (see HTTP interface)."""
    task = getattr(drone, "current_task", None)
    return (drone.state.mission_state != MissionState.SEARCHING
            or drone.state.detection_pending
            or getattr(task, "name", None) in BLOCKING_TASKS)


def handle_transit(drone: "Mavic", params):
    if interrupt_blocked(drone):
        return NO_CHANGE, BLOCKED_MESSAGE
    target = params["coords"]
    x, y = drone.current_pose[0], drone.current_pose[1]
    if abs(target[0] - x) < drone.target_precision and abs(target[1] - y) < drone.target_precision:
        return NO_CHANGE, f"Already at {_fmt_xy(target)}."
    print("interrupt: transit to", target)
    drone.push_task(TransitTask(target))
    return PLAN_UPDATED, f"Flying to {_fmt_xy(target)}. Search paused, resumes after."


def _area_already_searched(coverage, center, radius):
    """True if every coverage cell inside the circle is swept.
    False if any is unseen, or if the circle misses the grid entirely."""
    found_cell = False
    for r in range(coverage.rows):
        for c in range(coverage.cols):
            cx = coverage.x_start + (c + 0.5) * coverage.cell_size
            cy = coverage.y_start + (r + 0.5) * coverage.cell_size
            if (cx - center[0]) ** 2 + (cy - center[1]) ** 2 <= radius ** 2:
                found_cell = True
                if coverage.cells[r][c] != "swept":
                    return False
    return found_cell


def handle_investigate(drone: "Mavic", params):
    if interrupt_blocked(drone):
        return NO_CHANGE, BLOCKED_MESSAGE
    location, radius, timebox = params["location"], params["radius"], params["timebox"]
    if _area_already_searched(drone.coverage, location, radius):
        return NO_CHANGE, f"Area around {_fmt_xy(location)} already searched, no change."
    task = InvestigateTask(location, radius, timebox)
    print("interrupt: investigate", location, "radius", radius, "timebox", timebox)
    drone.push_task(task)
    # Only switch from SEARCHING; never overwrite CONFIRMING or FOUND.
    # drone.finish_current_task() switches back when the task ends.
    if drone.state.mission_state == MissionState.SEARCHING:
        drone.state.mission_state = MissionState.INVESTIGATING
    return PLAN_UPDATED, (f"Investigating {_fmt_xy(location)}, radius {radius:g} m, "
                          f"up to {timebox:g} s. Search paused.")


def handle_mission_config(drone: "Mavic", params):
    """Store the mission. Nothing flies it yet; that's a later PBI."""
    location = params["last_known_location"]
    drone.state.mission = {
        "mission_id": params["mission_id"],
        "last_known_location": [location["x"], location["y"]],
        "search_radius": params["search_radius"],
    }
    print("mission configured:", drone.state.mission["mission_id"])
    return PLAN_UPDATED, "Mission stored."


def detection_matches(drone, params):
    return ("detection_id" not in params
            or params["detection_id"] == drone.state.detection_id)


def handle_confirm_detection(drone, params):
    if not drone.state.detection_pending:
        return NO_CHANGE, "No detection pending."
    if not detection_matches(drone, params):
        return NO_CHANGE, "The reviewed detection is no longer pending."
    drone.state.detection_pending = False
    drone.state.mission_state = MissionState.FOUND
    print("person confirmed at", drone.state.detection_location)
    # person found, so fly home and end the mission (#75)
    log = getattr(drone, "mission_log", None)
    if log is not None:
        now = drone.getTime()
        log.add_event(now, "Person confirmed")
        jpeg = drone.state.detection_jpg
        if jpeg:
            identity = drone.state.detection_id
            log.confirmed_jpeg = bytes(jpeg)
            log.confirmed_detection = {
                "id": identity, "confirmed_at": now,
                "captured_at": getattr(drone.state, "detection_captured_at", None),
                "detected_at": getattr(drone.state, "detection_detected_at", None),
                "location_source": "frame_capture",
                "confidence": getattr(drone.state, "detection_confidence", None),
                "location": drone.state.detection_location,
            }
    drone.return_home("person found")
    return PLAN_UPDATED, "Person confirmed. Returning to launch automatically."


def handle_reject_detection(drone, params):
    if not drone.state.detection_pending:
        return NO_CHANGE, "No detection pending."
    if not detection_matches(drone, params):
        return NO_CHANGE, "The reviewed detection is no longer pending."
    drone.person_detector.snooze(drone.getTime())
    drone.state.detection_pending = False
    drone.state.person_detected = False
    drone.state.detection_jpg = None
    drone.state.detection_confidence = None
    drone.state.detection_location = None
    drone.state.detection_captured_at = None
    drone.state.detection_detected_at = None
    if getattr(getattr(drone, "current_task", None), "name", None) == "investigate":
        drone.state.mission_state = MissionState.INVESTIGATING
        return PLAN_UPDATED, "Detection rejected. Investigation continues."
    drone.state.mission_state = MissionState.SEARCHING
    return PLAN_UPDATED, "Detection rejected. Search continues."

def handle_return_home(drone, params):
    """Operator tells the drone to come home and end the mission (#75)."""
    if drone.current_task is not None and drone.current_task.name == "return_home":
        return NO_CHANGE, "Already going home."
    drone.return_home("operator")
    return PLAN_UPDATED, "Going home and ending the mission."
# Modifiers change the search plan without touching current_task.
# dispatch() adds each processed one to state.active_guidance.
MODIFIER_COMMANDS = (
    "exclude_area", "exclude_cell", "prioritize_area", "prioritize_cell",
    "unprioritize_cell", "unexclude_cell", "suggest_direction",
)


def handle_exclude_area(drone: "Mavic", params):
    location, radius = params["location"], params["radius"]
    plan, waypoints = drone.search_plan, drone.cell_waypoints
    if plan is None or waypoints is None:
        return NO_CHANGE, "No search plan yet, nothing to exclude."
    newly_excluded = 0
    for row, row_points in enumerate(waypoints):
        for col, (x, y) in enumerate(row_points):
            if ((x - location[0]) ** 2 + (y - location[1]) ** 2 <= radius ** 2
                    and plan.exclude_cell((row, col))):
                newly_excluded += 1
    if newly_excluded == 0:
        return NO_CHANGE, f"No unsearched cells around {_fmt_xy(location)}, no change."
    return PLAN_UPDATED, f"Excluded {newly_excluded} cells around {_fmt_xy(location)} from the search."


def selection_batch_blocked(drone):
    task = getattr(getattr(drone, "current_task", None), "name", None)
    return (drone.state.mission_state not in (MissionState.SEARCHING, MissionState.INVESTIGATING)
            or drone.state.detection_pending or task == "return_home")


def selected_cell_issue(drone, cell):
    plan = getattr(drone, "search_plan", None)
    if plan is None or not plan.valid_cell(cell):
        return "Cell is outside the accepted search grid."
    row, col = key = tuple(cell)
    if key in plan.completed_cells:
        return "Cell is already completed."
    if key in plan.excluded_cells:
        return "Cell is already excluded."
    if key in plan.blocked_cells:
        return "Cell is blocked."
    if plan.probabilities[row][col] <= 0:
        return "Cell has no remaining search likelihood."
    return None


def handle_exclude_cell(drone: "Mavic", params):
    plan = drone.search_plan
    if plan is None:
        return NO_CHANGE, "No search plan yet, nothing to exclude."

    cell = params["cell"]
    if not plan.valid_cell(cell):
        return NO_CHANGE, f"Cell {cell} is outside the search grid."
    if not plan.exclude_cell(cell):
        return NO_CHANGE, f"Cell {cell} is already excluded or completed."
    return PLAN_UPDATED, f"Cell {cell} excluded from the search."


def handle_unexclude_cell(drone: "Mavic", params):
    plan = drone.search_plan
    if plan is None:
        return NO_CHANGE, "No search plan yet, nothing to restore."

    cell = params["cell"]
    if not plan.valid_cell(cell) or not plan.unexclude_cell(cell):
        return NO_CHANGE, f"Cell {cell} is not currently excluded."
    return PLAN_UPDATED, f"Cell {cell} restored to the search."


def handle_clear_guidance(drone: "Mavic", params):
    plan = getattr(drone, "search_plan", None)
    excluded_count = priority_count = 0
    if plan is not None:
        excluded_count, priority_count = plan.clear_guidance()

    had_guidance = bool(drone.state.active_guidance)
    drone.state.active_guidance = []
    if not had_guidance and not excluded_count and not priority_count:
        return NO_CHANGE, "No active guidance to clear."
    return PLAN_UPDATED, (
        f"Cleared {excluded_count} exclusions and {priority_count} pending priorities."
    )


def handle_prioritize_area(drone: "Mavic", params):
    plan, waypoints = drone.search_plan, drone.cell_waypoints
    if plan is None or waypoints is None:
        return NO_CHANGE, "No search plan yet, nothing to prioritize."

    location, radius = params["location"], params["radius"]
    added = 0
    # Area selections enqueue matching cells in row-major order. Separate
    # area commands still retain the order in which the operator sent them.
    for row, row_points in enumerate(waypoints):
        for col, (x, y) in enumerate(row_points):
            if ((x - location[0]) ** 2 + (y - location[1]) ** 2 <= radius ** 2
                    and plan.prioritize_cell((row, col))):
                added += 1

    if added == 0:
        return NO_CHANGE, f"No new unsearched cells around {_fmt_xy(location)} to prioritize."
    return PLAN_UPDATED, (f"Added {added} cells around {_fmt_xy(location)} to the priority queue.")


def handle_prioritize_cell(drone: "Mavic", params):
    plan = drone.search_plan
    if plan is None:
        return NO_CHANGE, "No search plan yet, nothing to prioritize."

    cell = params["cell"]
    if not plan.valid_cell(cell):
        return NO_CHANGE, f"Cell {cell} is outside the search grid."
    if not plan.prioritize_cell(cell):
        return NO_CHANGE, f"Cell {cell} is already active, queued, or not searchable."
    return PLAN_UPDATED, f"Cell {cell} added to the priority queue."


def handle_unprioritize_cell(drone: "Mavic", params):
    plan = drone.search_plan
    if plan is None:
        return NO_CHANGE, "No search plan yet, nothing to remove from the priority queue."

    cell = params["cell"]
    if not plan.valid_cell(cell) or not plan.unprioritize_cell(cell):
        return NO_CHANGE, f"Cell {cell} is not in the pending priority queue."
    return PLAN_UPDATED, f"Cell {cell} removed from the priority queue."


def handle_suggest_direction(drone: "Mavic", params):
    return NO_CHANGE, (f"Direction {params['heading']:g}° recorded. "
                       "The search does not use directions yet.")


def _is_number(value):
    """Return whether value is a finite JSON number (excluding booleans)."""
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _validate_transit_params(params):
    coords = params.get("coords")
    if (not isinstance(coords, (list, tuple)) or len(coords) != 2
            or not all(_is_number(coord) for coord in coords)):
        return "transit params.coords must be an array of exactly two finite numbers"
    return None


def _validate_investigate_params(params):
    location = params.get("location")
    radius = params.get("radius")
    timebox = params.get("timebox")
    if (not isinstance(location, (list, tuple)) or len(location) != 2
            or not all(_is_number(coord) for coord in location)):
        return "investigate params.location must be an array of exactly two finite numbers"
    if not _is_number(radius) or radius <= 0:
        return "investigate params.radius must be a number greater than 0"
    if not _is_number(timebox) or timebox <= 0:
        return "investigate params.timebox must be a number of seconds greater than 0"
    return None


def _validate_area_params(params):
    location = params.get("location")
    radius = params.get("radius")
    if (not isinstance(location, (list, tuple)) or len(location) != 2
            or not all(_is_number(coord) for coord in location)):
        return "params.location must be an array of exactly two finite numbers"
    if not _is_number(radius) or radius <= 0:
        return "params.radius must be a number greater than 0"
    return None


def _validate_cell_params(params):
    cell = params.get("cell")
    if (not isinstance(cell, (list, tuple)) or len(cell) != 2
            or any(not isinstance(index, int) or isinstance(index, bool) or index < 0
                   for index in cell)):
        return "params.cell must be an array of two non-negative integer indexes [row, col]"
    return None


def _validate_detection(params):
    detection_id = params.get("detection_id")
    if "detection_id" in params and (type(detection_id) is not int or detection_id < 0):
        return "detection_id must be a nonnegative integer"
    return None


def _validate_no_params(params):
    # These command handlers need no command-specific fields.
    return None


def _validate_direction_params(params):
    heading = params.get("heading")
    if not _is_number(heading) or not 0 <= heading < 360:
        return "suggest_direction params.heading must be a number of degrees from 0 up to 360"
    return None


def _validate_mission_config_params(params):
    mission_id = params.get("mission_id")
    location = params.get("last_known_location")
    radius = params.get("search_radius")
    if not isinstance(mission_id, str) or not mission_id.strip():
        return "mission_config needs a non-empty mission_id"
    if (not isinstance(location, dict)
            or not _is_number(location.get("x"))
            or not _is_number(location.get("y"))):
        return "mission_config needs last_known_location with numeric x and y"
    if not _is_number(radius) or radius <= 0:
        return "mission_config needs search_radius greater than 0"
    return None


@dataclass(frozen=True)
class CommandDefinition:
    handler: Callable
    validate_params: Callable[[dict], str | None]


COMMANDS = {
    "transit": CommandDefinition(handle_transit, _validate_transit_params),
    "investigate": CommandDefinition(handle_investigate, _validate_investigate_params),
    "mission_config": CommandDefinition(handle_mission_config, _validate_mission_config_params),
    "confirm_detection": CommandDefinition(handle_confirm_detection, _validate_detection),
    "reject_detection": CommandDefinition(handle_reject_detection, _validate_detection),
    "exclude_area": CommandDefinition(handle_exclude_area, _validate_area_params),
    "exclude_cell": CommandDefinition(handle_exclude_cell, _validate_cell_params),
    "unexclude_cell": CommandDefinition(handle_unexclude_cell, _validate_cell_params),
    "clear_guidance": CommandDefinition(handle_clear_guidance, _validate_no_params),
    "prioritize_area": CommandDefinition(handle_prioritize_area, _validate_area_params),
    "prioritize_cell": CommandDefinition(handle_prioritize_cell, _validate_cell_params),
    "unprioritize_cell": CommandDefinition(handle_unprioritize_cell, _validate_cell_params),
    "suggest_direction": CommandDefinition(handle_suggest_direction, _validate_direction_params),
    "return_home": CommandDefinition(handle_return_home, _validate_no_params),
}


def dispatch(drone: "Mavic", command):
    """Run the handler for a command. Unknown types are logged, never raised,
    since they come from web requests and must not crash the controller loop."""
    if not isinstance(command, dict):
        print("invalid command body")
        return

    command_type = command.get("type")
    if not isinstance(command_type, str):
        print("invalid command type:", command_type)
        return

    definition = COMMANDS.get(command_type)
    if definition is None:
        print("unknown command type:", command_type)
        return
    run_id = command.get("run_id")
    if run_id is not None and run_id != getattr(getattr(drone, "mission_log", None), "run_id", None):
        record_guidance(drone, command, "processed", NO_CHANGE, "The command belongs to a different mission run.")
        return
    if command.get("selection_batch") is True and selection_batch_blocked(drone):
        record_guidance(drone, command, FAILED, FAILED, "Area exclusion blocked by the current mission state.")
        return
    if command.get("selection_batch") is True:
        issue = selected_cell_issue(drone, command["params"]["cell"])
        if issue:
            record_guidance(drone, command, "processed", NO_CHANGE, issue)
            return
    try:
        outcome, message = definition.handler(drone, command.get("params", {}))
        status = "processed"
    except Exception as error:
        # Backstop: a bug in any handler must never kill the control loop
        print(f"command {command_type} failed: {error}")
        status, outcome, message = FAILED, FAILED, f"{command_type} failed: {error}"
    record_guidance(drone, command, status, outcome, message)
    if command_type in MODIFIER_COMMANDS and status == "processed":
        # Swap in a new list so Flask never serializes one mid-append
        drone.state.active_guidance = drone.state.active_guidance + [{
            "command_id": command.get("command_id"),
            "type": command_type,
            "params": command.get("params", {}),
        }]


def record_guidance(drone: "Mavic", command, status, outcome, message):
    """Publish a command's result to /state as last_guidance."""
    drone.state.last_guidance = {
        "command_id": command.get("command_id"),
        "type": command.get("type"),
        "status": status,
        "outcome": outcome,
        "message": message,
    }
    log = getattr(drone, "mission_log", None)
    command_type = command.get("type")
    if (log is not None and log.terminal is None and status != "received"
            and command.get("run_id", log.run_id) == log.run_id
            and (outcome != PLAN_UPDATED or command_type in (
                *MODIFIER_COMMANDS, "clear_guidance", "investigate", "reject_detection"))):
        log.add_event(drone.getTime(), message, command={
            **drone.state.last_guidance,
            "params": command.get("params", {}),
            "selection_batch": command.get("selection_batch") is True,
        })
