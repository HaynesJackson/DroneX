## Drone HTTP interface

Server runs inside the drone controller on `127.0.0.1:5000`.

### GET /state

Returns current drone state.
```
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
```

This response is produced by `DroneState.to_dict()` in
`system/controllers/mavic2pro_patrol/drone_state.py`. If fields are
added or renamed there, update this document in the same change.

`mission_state` is one of:

- `idle`: no valid mission yet
- `ready`: valid mission submitted, waiting for start
- `searching`: running the main search
- `investigating`: doing a time-boxed operator task (`current_task` names which)
- `confirming`: person detected, waiting for operator confirm/reject
- `found`: operator confirmed the person



### GET /mission

Returns the current mission data and state.

```
{
  "mission_state": "ready",
  "mission": {
    "last_known_position": [0.0, 0.0],
    "minutes_since_seen": 0,
    "person": {
      "age_group": "unknown",
      "mobility": "unknown",
      "physical_condition": "unknown",
      "mobility_limitations": "unknown",
      "familiar_with_area": "unknown",
      "possible_destinations": [],
      "notes": ""
    },
    "weather": {"since_disappearance": "clear", "current": "clear"},
    "drone": {
      "start_position": [0.0, 0.0],
      "max_flight_minutes": 30.0,
      "detection_range": 20.0
    }
  }
}
```

### POST /mission

Submits mission data. Every field is optional; missing fields use the
defaults shown above. Each POST replaces the whole mission.

Only allowed while `mission_state` is `idle` or `ready`.

On success (200):

```
{"status": "accepted", "mission_state": "ready"}
```

On bad input (400), one error per bad field, and nothing changes:

```
{
  "status": "rejected",
  "errors": [
    {"field": "drone.detection_range", "message": "must be a number greater than 0"},
    {"field": "person.mobility", "message": "must be one of ['low', 'medium', 'high', 'unknown']"}
  ]
}
```

If the mission has already started (409):

```
{"status": "rejected", "errors": [{"field": null, "message": "mission can only be changed before it starts"}]}
```




### POST /command

Sends a command to the drone. Body:

```
{"type": "transit", "params": {"coords": [10, 5]}}
```

Returns:

```
{"status": "accepted", "command_id": 1}
```

`command_id` increments on each accepted command. Poll `/state` and
wait for `last_command_id` to match to confirm the drone picked it up.