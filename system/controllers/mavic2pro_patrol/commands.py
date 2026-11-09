"""Operator commands. Each command type maps to a handler taking (drone, params).

A handler may push a task, pop the stack, change state, or do nothing.
"""

from typing import TYPE_CHECKING

from drone_state import MissionState
from tasks import TransitTask

if TYPE_CHECKING:
    from drone import Mavic


def handle_transit(drone: "Mavic", params):
    target = params["coords"]
    print("interrupt: transit to", target)
    drone.push_task(TransitTask(target))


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

COMMAND_HANDLERS = {
    "transit": handle_transit,
    "mission_config": handle_mission_config,
    "confirm_detection": handle_confirm_detection,
    "reject_detection": handle_reject_detection,
}


def dispatch(drone: "Mavic", command):
    """Run the handler for a command. Unknown types are logged, never raised,
    since they come from web requests and must not crash the controller loop."""
    handler = COMMAND_HANDLERS.get(command.get("type"))
    if handler is None:
        print("unknown command type:", command.get("type"))
        return
    try:
        handler(drone, command.get("params", {}))
    except Exception as error:
        # Backstop: a bug in any handler must never kill the control loop
        print(f"command {command.get('type')} failed: {error}")