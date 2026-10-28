"""Operator commands. Each command type maps to a handler taking (drone, params).

A handler may push a task, pop the stack, change state, or do nothing.
"""

from typing import TYPE_CHECKING

from tasks import TransitTask

if TYPE_CHECKING:
    from drone import Mavic


def handle_transit(drone: "Mavic", params):
    target = params["coords"]
    print("interrupt: transit to", target)
    drone.push_task(TransitTask(target))


COMMAND_HANDLERS = {
    "transit": handle_transit,
}


def dispatch(drone: "Mavic", command):
    """Run the handler for a command. Unknown types are logged, never raised,
    since they come from web requests and must not crash the controller loop."""
    handler = COMMAND_HANDLERS.get(command.get("type"))
    if handler is None:
        print("unknown command type:", command.get("type"))
        return
    handler(drone, command.get("params", {}))
