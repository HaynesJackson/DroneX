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


def handle_transit(drone: "Mavic", params):
    target = params["coords"]
    print("interrupt: transit to", target)
    drone.push_task(TransitTask(target))


def handle_investigate(drone: "Mavic", params):
    task = InvestigateTask(params["location"], params["radius"], params["timebox"])
    print("interrupt: investigate", params["location"], "radius", params["radius"], "timebox", params["timebox"])
    drone.push_task(task)
    # Only switch from SEARCHING; never overwrite CONFIRMING or FOUND.
    # drone.finish_current_task() switches back when the task ends.
    if drone.state.mission_state == MissionState.SEARCHING:
        drone.state.mission_state = MissionState.INVESTIGATING

def handle_mission_config(drone: "Mavic", params):
    """Store the mission. Nothing flies it yet; that's a later PBI."""
    location = params["last_known_location"]
    drone.state.mission = {
        "mission_id": params["mission_id"],
        "last_known_location": [location["x"], location["y"]],
        "search_radius": params["search_radius"],
    }
    print("mission configured:", drone.state.mission["mission_id"])

def handle_confirm_detection(drone, params):
    if not drone.state.detection_pending:
        return
    drone.state.detection_pending = False
    drone.state.mission_state = MissionState.FOUND
    print("person confirmed at", drone.state.detection_location)

def handle_reject_detection(drone, params):
    if not drone.state.detection_pending:
        return
    drone.state.detection_pending = False
    drone.state.person_detected = False
    drone.state.mission_state = MissionState.SEARCHING
    drone.person_detector.snooze(drone.getTime())   # don't re-alert on the same person right away
    print("detection rejected, resuming search")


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


def _validate_no_params(params):
    # These command handlers need no command-specific fields.
    return None


@dataclass(frozen=True)
class CommandDefinition:
    handler: Callable
    validate_params: Callable[[dict], str | None]


COMMANDS = {
    "transit": CommandDefinition(handle_transit, _validate_transit_params),
    "investigate": CommandDefinition(handle_investigate, _validate_investigate_params),
    "mission_config": CommandDefinition(handle_mission_config, _validate_mission_config_params),
    "confirm_detection": CommandDefinition(handle_confirm_detection, _validate_no_params),
    "reject_detection": CommandDefinition(handle_reject_detection, _validate_no_params),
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
    try:
        definition.handler(drone, command.get("params", {})) # Execute the command handler
    except Exception as error:
        # Backstop: a bug in any handler must never kill the control loop
        print(f"command {command.get('type')} failed: {error}")
