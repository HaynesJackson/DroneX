# S01 Mission Initialization

## Requirement

PR-01: The system shall allow the operator to define and initialize a missing person search.

## Technical Question

Can a JSON mission configuration be validated and used by the Webots controller to initialize a missing-person search?

## Approach

A `mission.json` file defines:

- mission ID
- mission type
- search altitude

The Webots Python controller loads and validates the mission before starting the drone.

If the mission is valid, the drone ascends to the configured search altitude and enters a `SEARCH_READY` state.

If the mission is invalid, initialization is rejected.

## Experiment

1. Load a valid `mission.json` with a 10 m search altitude.
2. Validate the required fields.
3. Start the Mavic controller in Webots.
4. Verify the drone ascends to the configured altitude.
5. Verify the controller reports `SEARCH_READY`.
6. Test invalid mission input using a negative search altitude.

## Results

The valid mission file loaded and validated successfully.

The drone ascended from ground level to approximately 10 m and entered the `SEARCH_READY` state near the configured search altitude.

This demonstrates that mission parameters can be stored outside the controller and used to initialize drone behavior.

Invalid mission input with a negative search altitude was rejected before mission initialization.

## Evidence

Valid mission initialization:

![Valid mission initialization](validrun.png)

Invalid mission rejection:

![Invalid mission rejection](invalidrun.png)

Additional evidence:
- `mission.json`
- `controllers/mission_init/mission_init.py`
- `worlds/mission_init.wbt`

## Decision

Use and extend.

JSON-based mission configuration is feasible for mission initialization and can be extended later with additional mission parameters such as search area, waypoints, and operator-provided information.

## What We Learned

- A JSON file can define mission initialization parameters outside of the Webots controller.
- The Webots Python controller can validate mission input before starting the drone.
- The configured search altitude can directly control drone initialization behavior.
- Invalid mission parameters can be rejected before flight begins.
- The current hover behavior is sufficient for feasibility testing, but altitude state reporting can be refined later.