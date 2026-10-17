## Drone HTTP interface

Server runs inside the drone controller on `127.0.0.1:5000`.

### GET /state

Returns current drone state.

{
  "position": [x, y, z],
  "heading": 0.0,
  "altitude": 0.0,
  "is_moving": false,
  "mission_state": "idle",
  "current_task": null,
  "task_stack": [],
  "destination": null,
  "reached_location": false,
  "obstacle_ahead": false,
  "person_detected": false,
  "last_command_id": 0
}

This response is produced by `DroneState.to_dict()` in
`system/controllers/mavic2pro_patrol/drone_state.py`. If fields are
added or renamed there, update this document in the same change.

`mission_state` is one of: idle, searching, investigating, found.

### POST /command

Sends a command to the drone. Body:

{"type": "transit", "params": {"coords": [10, 5]}}

Returns:

{"status": "accepted", "command_id": 1}

`command_id` increments on each accepted command. Poll `/state` and
wait for `last_command_id` to match to confirm the drone picked it up.