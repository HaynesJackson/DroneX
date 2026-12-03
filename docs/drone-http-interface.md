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
  "current_task_progress": {},
  "task_stack": [],
  "task_stack_depth": 0,
  "destination": null,
  "reached_location": false,
  "obstacle_ahead": false,
  "person_detected": false,
  "detection_id": 0,
  "detection_location": null,
  "detection_pending": false,
  "battery_percent": 100,
  "low_battery": false,
  "end_reason": null,
  "last_command_id": 0,
  "last_guidance": null,
  "active_guidance": [],
  "prioritized_cells": [],
  "excluded_cells": [],
  "completed_cells": [],
  "blocked_cells": [],
  "search_target_cell": null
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
- `ended`: the drone flew home, landed, and the mission is over. `end_reason` says why: `low battery`, `operator`, `person found`, or `area searched`. The battery stops draining once the mission has ended.

#### Tasks and interrupts

`current_task` is the name of the task the drone is running:
`probability_search` (the main search, set when the mission starts), `transit`,
`investigate`, or `return_home`. `task_stack` lists the names of paused tasks,
oldest first, and `task_stack_depth` is its length.

An interrupt command (`transit`, `investigate`) pauses the current task onto
`task_stack`. When the interrupt finishes, the paused task resumes from its
saved progress. Only one interrupt can run at a time (see `POST /command`).
Example during an investigate:

```
"mission_state": "investigating",
"current_task": "investigate",
"current_task_progress": {"phase": "search", "center": [-45, 15], "waypoint": 12, "waypoint_count": 40, "time_left": 31.5},
"task_stack": ["probability_search"],
"task_stack_depth": 1
```

When the investigate finishes, the state returns to `"searching"`,
`"probability_search"`, `[]`, `0`.

**Where the drone goes after an interrupt:** back to the probability cell the
search was heading to before the interrupt. During a cell's square spiral,
the saved task rejoins the previous sweep anchor and resumes the same waypoint.
The search plan retains completed, excluded, and blocked cells; it does not
restart. Cells flown over during an interrupt or obstacle avoidance are not
automatically marked completed.

`return_home` is not an interrupt: it clears `task_stack` and the drone does not resume searching. It starts when the battery is low, when the operator sends `return_home`, when a person is confirmed, or when the whole search area is done. Once the drone is above home it lands, and `mission_state` becomes `ended`.

`current_task_progress` is the current task's saved progress:

| Task | Fields |
|---|---|
| `probability_search` | `target_cell` `[row, col]` or `null`, `arrived`, `phase`, `waypoint`, `waypoint_count`, `completed_cells`, `excluded_cells`, `blocked_cells` (counts), `blocked_reasons`, `cell_search_complete`, `last_completed_cell`, `search_complete`, `completion_reason` |
| `transit` | `target` `[x, y]` |
| `investigate` | `phase` (`transit` or `search`), `center`, `waypoint`, `waypoint_count`, `time_left` (seconds) |
| `return_home` | `home` `[x, y]` |

`active_guidance` lists accepted guidance modifiers since the mission started or
the most recent `clear_guidance`, oldest first, as
`{"command_id", "type", "params"}`. A `clear_guidance` command empties the list
and is not added to it. See modifiers under `POST /command`.
`prioritized_cells` lists pending priority cells as `[row, col]` pairs in the
order they will be searched. A cell is removed from this list when selected as
the current target. `search_target_cell` reports that active probability-search
cell, including while an interrupt task is running; it is `null` before the
search selects a cell. `excluded_cells` and `completed_cells` list the cell
indexes currently excluded from search and already completed, respectively.
`blocked_cells` lists `[row, col]` pairs that the controller could not search;
it is available even while another task is running.

Probability search travels to a cell's center, follows a square spiral, records
that cell once, and continues to the next eligible cell in probability order.
Its `phase` is `transit`, `search`, `avoiding`, `complete`, or `incomplete`.
For above-canopy search flights, the existing lidar reflex temporarily overrides
steering when an obstacle is close. The pending spiral waypoint is retained;
after avoidance the task rejoins its previous sweep anchor. A missed segment
must be retraced before it counts toward completion.

After 30 simulation seconds without waypoint progress, or repeated failed
sweep rejoining, the cell is added to `blocked_reasons` as
`{"cell": [row, col], "reason": "..."}` and the drone continues elsewhere.
Blocked cells remain incomplete and are not retried repeatedly within the same
mission. A fresh mission starts a new plan.

`cell_search_complete` becomes true when a cell finishes and resets when the
next cell starts. `last_completed_cell` retains the latest completed index.
`search_complete` means there are no unfinished eligible cells and no blocked
cells. `completion_reason` distinguishes `all_eligible_cells_completed`,
`no_eligible_cells`, `all_cells_excluded`, and `blocked_cells`; it is `null`
while selectable work remains. When the search is exhausted (`complete` or `incomplete`), the drone flies home, lands, and the mission ends with `end_reason` = `area searched`. It does not represent finding the missing person.


### GET /map_geometry

Returns the map reference, cell size, grid dimensions, and terrain/search bounds
in Webots meters. `terrain_outline` contains four [latitude, longitude] corners
for the UI map. Missing, invalid, or outdated map metadata returns 503 with an
`error` message; reload Webots to regenerate it.

### GET /probability_map

Returns the accepted mission's probability grid: `origin_x`, `origin_y`,
`cell_size`, `num_rows`, `num_cols`, and `probabilities[row][col]` (row 0 is
south, values sum to 1). Before a valid mission is accepted it returns 404 with
`{"status": "not_ready"}`. The Operator UI uses it to shade cells by probability
(zero-probability cells dark red) and outline the plausible search area (see `docs/probability_map.md`).

### GET /cell_waypoints

Returns one center point for every probability grid cell after a valid mission
has been accepted. `cell_waypoints` uses WGS84 `[latitude, longitude]` pairs
for geographic clients. `navigation_cell_waypoints` contains the same points
in Webots ENU `[x, y]` meters for flight navigation. Both are row-major and
indexed like the terrain labels and probability grid. The response includes
the coordinate systems, axis orders, cell size, and grid dimensions.
`search_cells` contains each positive-probability cell's `row`, `col`,
`probability`, four WGS84 `corners`, and a Webots ENU `navigation_center`
`[x, y]`, ready for map display and area guidance. Before a valid mission is
accepted, the endpoint returns 404.

### GET /camera/stream

Returns a continuous MJPEG stream containing the
latest Webots camera frame as a JPEG. The framerate is configurable from 5
to 30 frames per second and defaults to 5 (JPEG quality 70); the first frame is
available after the controller's first camera capture. The Operator UI embeds
this endpoint directly in its Live Camera panel.

### GET /camera/settings

Returns the current preview settings:

```
{"fps": 5, "enabled": true}
```

### POST /camera/settings

Updates the preview rate and/or enabled state. `fps` must be an integer from 5
through 30, and `enabled` must be a boolean. Either field may be sent by itself.

Request:

```
{"fps": 15}
```

Success (200):

```
{"status": "accepted", "fps": 15, "enabled": true}
```

Invalid input returns 400 with an `error` message. The Live Camera slider and
toggle use this endpoint. Disabling the preview stops JPEG encoding and
streaming, while camera capture for person detection continues at its existing
cadence.

Camera reads and JPEG encoding remain on the Webots controller thread. Preview
capture is throttled independently from person detection, which continues to
run on its existing worker thread and capture cadence. Higher preview rates may
increase simulation cost. To assess the preview's cost, compare the Webots step
rate with the Live Camera toggle on and off, using the same world, mission,
frame-rate setting, and rendering settings. The project has not set a numerical
acceptable margin yet; record that agreed threshold and the measured rates when
running this check.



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

### GET /coverage

Shows which parts of the search area the drone has already searched.
Each cell in the grid is either "unseen" or "swept".

```
{
  "cell_size": 2,
  "rows": 15,
  "cols": 25,
  "coverage_percent": 2.4,
  "cells": [["unseen", "swept", ...], ...],
  "nearest_unseen": [-31.0, 21.0]
}
```

- `coverage_percent`: how much of the area has been searched (0 to 100)
- `nearest_unseen`: the closest cell that has not been searched yet (null if all cells are searched)

Code: `coverage_grid.py`

### GET /search_area

Shows the area where the missing person could be. It is a circle around the
last known position. For this simulation the radius is 3% of the estimated
walking distance (walking speed x minutes missing), limited to 20–50 m.
The speed depends on age, mobility, and weather. Person spawning uses the same
circle, excludes water, and stays inside the map.

Before a mission is sent:

```
{"status": "no mission yet"}
```

After a mission is accepted:

```
{
  "center": [-45, 15],
  "radius": 50,
  "x_min": -95,
  "y_min": -35,
  "width": 100,
  "height": 100
}
```

When a mission is accepted, the coverage grid is rebuilt to cover this area.

Code: `search_area.py`

### GET /results

Shows what happened during the mission, for the results page after the
mission ends. The drone saves its position every 2 seconds and records
important events.

Before a mission starts:

```
{"status": "no mission yet"}
```

After the mission has started:

```
{
  "end_reason": "operator",
  "person_found": false,
  "coverage_percent": 0.5,
  "path": [[-0.0, 2.5], [-0.2, 2.5], ...],
  "events": [
    {"time": 52, "event": "mission started"},
    {"time": 66, "event": "going home: operator"},
    {"time": 106, "event": "mission ended: operator"}
  ]
}
```

- `end_reason`: why the mission ended (`null` while it is still running).
  See `ended` under `mission_state`.
- `person_found`: true if the mission ended because the person was found
- `coverage_percent`: how much of the search area was searched (0 to 100)
- `path`: the [x, y] points the drone flew through
- `events`: important moments, with the simulation time in seconds

A new mission starts a new log.

Code: `mission_log.py`


### POST /command

Sends a command to the drone. The body must be a JSON object with a known
string `type` and an object-valued `params` field. Command types and parameters
are defined together in `system/controllers/mavic2pro_patrol/commands.py`:

- `transit`: `params.coords` must be an array of exactly two finite numbers.
  Interrupt: flies straight to the point, then resumes the previous task.
  Guidance: `plan_updated`, or `no_change` if the drone is already there.
- `investigate`: `params.location` must be an array of exactly two finite
  numbers, `params.radius` (meters) must be greater than zero, and
  `params.timebox` (seconds of simulation time) must be greater than zero.
  Interrupt: flies to `location`, sweeps an outward spiral out to `radius`,
  and ends when the spiral is complete or `timebox` expires, whichever comes
  first. The timebox includes travel time. While it runs, `mission_state` is
  `investigating`. Afterward the previous task resumes and `mission_state`
  returns to `searching`. Guidance: `plan_updated`, or `no_change` (no task
  pushed) if every coverage cell inside the radius is already swept.
- `mission_config`: `params.mission_id` must be a non-empty string,
  `params.last_known_location` must contain finite numeric `x` and `y`, and
  `params.search_radius` must be greater than zero. Stores the mission in
  `/state.mission`; the drone does not fly it yet. Guidance: `plan_updated`.
- `confirm_detection`: no params. Accepted only while a detection is pending.
  Sets `mission_state` to `found` and clears `detection_pending`. The drone then flies home and lands (`end_reason` = `person found`).
  Guidance: `plan_updated`, or `no_change` if the detection was already
  handled by the time the drone runs it.
- `reject_detection`: no params. Accepted only while a detection is pending.
  Clears the detection, sets `mission_state` back to `searching`, and snoozes
  the detector so it doesn't re-alert on the same person right away.
  Guidance: `plan_updated`, or `no_change` if the detection was already
  handled by the time the drone runs it.
- `return_home`: no params. Stops the search and flies back to where the mission started, then lands and ends the mission with `end_reason` = `operator`. Guidance: `plan_updated`, or `no_change` if the drone is already going home.

**Modifiers** change the search plan without touching `current_task`. Each one
accepted is added to `/state.active_guidance`.

- `exclude_area`: `params.location` (two finite numbers) and `params.radius`
  (greater than zero). Removes every unsearched probability cell whose center
  is inside the circle from the search plan. Guidance: `plan_updated` with the
  number of cells excluded, or `no_change` if there were none to exclude.
- `exclude_cell`: `params.cell` is a `[row, col]` pair of non-negative integer
  indexes. Removes that cell from the search plan and from the pending priority
  queue. If it is the active target, the search selects another cell on its
  next step. Completed cells are unchanged. Guidance: `plan_updated`, or
  `no_change` if the cell is already excluded or completed.
- `unexclude_cell`: same `params.cell` shape as `exclude_cell`. Removes that
  cell from the exclusion set so it is eligible for normal probability search,
  subject to its probability. It is not automatically added to the priority
  queue. Guidance: `plan_updated`, or `no_change` if the cell is not currently
  excluded.
- `prioritize_area`: same params as `exclude_area`. The search adds every
  unsearched cell center inside the circle to the priority queue in
  row-major order. Later area commands append after earlier selections.
  Guidance: `plan_updated` with the number of cells added, or `no_change` if
  there were no new searchable cells.
- `prioritize_cell`: `params.cell` is a `[row, col]` pair of non-negative
  integer indexes. Adds that unsearched cell to the end of the priority queue.
  Duplicate, completed, excluded, blocked, active, or out-of-grid cells are not
  added. Guidance: `plan_updated`, or `no_change` if it could not be added.
- `unprioritize_cell`: same `params.cell` shape as `prioritize_cell`. Removes
  that cell from the pending priority queue without changing the active target.
  Guidance: `plan_updated`, or `no_change` if the cell was not pending.
- `clear_guidance`: no params. Clears all pending priority cells and exclusions,
  and empties `/state.active_guidance`. Completed and blocked cells and the
  current target are preserved. Guidance: `plan_updated`, or `no_change` if
  there was no guidance to clear.
- `suggest_direction`: `params.heading`, degrees from 0 up to (not including)
  360. Recorded only; the search does not use directions yet. Guidance: `no_change`.

When the current cell finishes, the search takes the next eligible cell from
`prioritized_cells` before returning to probability order. Priority cells are
marked completed through the same full-cell search as other cells. The queue
is mission-local and starts empty when a new search plan is created. Modifiers
are available through `POST /command` after the mission starts.

Example request:

```
{"type": "transit", "params": {"coords": [10, 5]}}
```

Exclude, prioritize, and remove one cell from the pending queue with:

```
{"type": "exclude_cell", "params": {"cell": [2, 3]}}
{"type": "prioritize_cell", "params": {"cell": [2, 3]}}
{"type": "unprioritize_cell", "params": {"cell": [2, 3]}}
{"type": "unexclude_cell", "params": {"cell": [2, 3]}}
{"type": "clear_guidance", "params": {}}
```

Returns:

```
{"status": "accepted", "command_id": 1}
```

`command_id` means the command was accepted by the HTTP interface. It increments
only for accepted commands; a rejected request does not change the pending
command or `last_command_id`. The ID does not indicate that the controller has
started or completed the command. `/state.last_command_id` reports the latest
accepted command ID. To see what the drone did with it, read
`/state.last_guidance` (see below).

Invalid JSON, a non-object body, unknown or missing type, missing or
non-object `params`, or invalid command-specific parameters return HTTP 400:

```
{"status": "rejected", "error": "transit params.coords must be an array of exactly two finite numbers"}
```

These return HTTP 409 and change nothing:

- **Before the mission starts** (`mission_state` is `idle` or `ready`):
  interrupts get `"Navigation requires a started mission."` and modifiers get
  `"Search guidance requires a started mission."`, in the
  `{"status": "rejected", "errors": [{"field": null, "message": ...}]}` shape.
- **Command slot busy:** any command sent before the drone has picked up the
  previous one (normally a few milliseconds). Retry.
- **Interrupt blocked:** an interrupt is refused unless `mission_state` is
  `searching`, no detection is pending, and `current_task` is not `transit`,
  `investigate`, or `return_home`. This is what stops a second interrupt
  from replacing the first.

The two `409` cases after the mission starts use the `{"status": "rejected", "error": ...}` shape.

Example investigate request:

```
{"type": "investigate", "params": {"location": [-45, 15], "radius": 10, "timebox": 60}}
```

#### Guidance feedback: `/state.last_guidance`

Reports what the drone did with the most recent accepted command (`null`
until the first one):

```
"last_guidance": {
  "command_id": 7,
  "type": "investigate",
  "status": "processed",
  "outcome": "plan_updated",
  "message": "Investigating (-45, 15), radius 10 m, up to 60 s. Search paused."
}
```

- `command_id`: matches the ID returned by `POST /command`.
- `status`: `received` (accepted, not yet run), then `processed`, or `failed`
  if the handler raised an error. The `POST /command` response has already
  been sent by then, so a crash shows up here, not as an HTTP code.
- `outcome`: `null` while `received`, then `plan_updated`, `no_change`, or
  `failed`. Each command's possible outcomes are listed above. Any command that
  arrives after the mission stops being active gets `no_change`, and so does an
  interrupt that becomes blocked between being accepted and being run.
- `message`: a sentence for the operator.
