# Configurable drone characteristics (#98)

The mission.drone object contains speed_mps (0.5–3 m/s, default 0.5) and camera_fov_degrees (20–90 degrees, default 45). Omitted values use defaults. Existing saved scenarios explicitly retaining 1 m/s keep that value; changing the default does not rewrite their snapshots. Numbers, units, field-specific validation and atomic mission replacement are covered by tests.

## Speed correction and measured limits

The previous probe omitted WorldInfo defaultDamping, although the project requires linear/angular damping 0.5. Its earlier measurements (0.715 and 1.687 m/s) were therefore not representative of the project. With damping corrected, the original absolute -1 pitch cap produced only about 0.269 and 0.521 m/s for 0.5/2 m/s requests.

The minimal correction scales the existing forward steering budget to two disturbance units per requested m/s, with proportional velocity-error feedback and a bounded [-6,1] disturbance. Waypoint choice, yaw, turning-only behavior, climb logic and the final obstacle override remain in place. The new 0.5 m/s default retains the original initial -1 forward effort. Default 1 m/s had not been a measured match for the old controller.

Executed R2025a probe with the actual Mavic steering/loop, required damping and 96 samples per cruise segment:

| Requested m/s | Measured horizontal mean m/s | Signed error m/s |
| --- | --- | --- |
| 0.5 | 0.511009 | +0.011009 |
| 1.0 | 0.991707 | -0.008293 |
| 2.0 | 1.943928 | -0.056072 |
| 3.0 | 2.913293 | -0.086707 |

These are measured errors, not a stakeholder-approved tolerance or proof of identical performance over terrain, turns or obstacles. The bounded forward controller supports different measured settings across the range in the matched straight-flight fixture. Terrain/turn corrections can reduce actual travel speed.

## Camera and mission acceptance

The actual world Camera now has Zoom from 20 to 90 degrees. getMinFov/getMaxFov/setFov use radians and run on the simulation thread; Flask reads cached capability values. Unsupported or ignored device settings surface errors and block Start. Probes report exactly 30 and 80 degrees after the corresponding settings.

CoverageGrid still marks the cell under the drone; there is no camera-footprint model to replace. Probability/search heatmaps remain #71's work. Mission acceptance stages validation, probability map, waypoints, area and coverage before replacing any accepted state.

## Reproduction

Install the documented project dependencies and run:
- python -m unittest discover -s tests
- node --test tests/*.test.cjs
- python tests/run_webots_characteristics_probe.py --webots <Webots executable>
- python tests/run_webots_characteristics_probe.py --webots <Webots executable> --low-speed 1 --high-speed 3

The fixture excludes RF-DETR and geographic conversion, so it is a component physics test. The separate full-project verification uses the real world, map supervisor, GPS conversion, model weights and camera; see the updated PR description for its exact executed results.

For independent full-world review, submit 0.5 and 2 m/s missions on the same straight patrol leg, compare displacement over simulation time after climb/acceleration, then repeat 1/3 m/s. Compare 30/80-degree camera images at the same stationary pose. Check /mission round-trip and rejection persistence, waypoint progress, obstacle override and investigate/resume. No numerical acceptance tolerance is invented here.

## Confirmed startup defect and minimal correction

Final acceptance testing found a real #98 defect that the earlier speed-change probe missed: selecting 3 m/s from near rest while already aligned with a destination immediately requested -6 forward disturbance. In a no-wall physics fixture and the actual R2025a team world, the drone overturned before cruising (actual-world absolute roll reached 3.10 radians). This is distinct from the slower speeds during turns.

The adapter now bounds its forward budget by min(2 * target_speed, 1 + 2 * max(0, measured_forward_speed)). Initial effort stays at the original -1; higher effort becomes available as the drone accelerates. The default 0.5 m/s behavior is algebraically unchanged for every measured speed. Navigation, yaw, waypoint arrival logic, obstacle override, configuration ranges and camera behavior are unchanged. Haiden and Shubham should independently review this small adapter correction before merge; no replacement controller was introduced.

Focused validation after the correction:

- Six adapter/validation tests pass, including the new aligned high-speed startup regression.
- The real Webots probe with 3/3 m/s (same setting in both windows) completes from rest: measured means 2.772833 then 2.913293 m/s.
- The modified-controller speed-change probe measures 0.511009 / 2.913290 m/s for requested 0.5 / 3.
- The previously failing actual-world aligned transit stays upright (maximum absolute roll 0.008781 radians) and reaches approximately (-149.58,2.92) for destination (-150,2.46); straight-flight median is 2.819966 m/s. The mean 2.582439 includes acceleration and terrain effects.
- Matched full-world transit measurements before this startup correction already showed 0.509787 versus 2.829817 m/s means in straight samples for 0.5/3 requests. The correction preserves the steady-speed behavior while fixing startup.

Reproduce the added startup regression with:
python tests/run_webots_characteristics_probe.py --webots <Webots executable> --low-speed 3 --high-speed 3

Full-world speed behavior is acceptable for #98's measurable-configurability criterion after this correction. These are observed values, not an official accuracy tolerance or a promise of requested speed through every turn.

Separate #96 finding: a controlled physical wall triggers the real lidar and preserves the existing yaw/zero-pitch override at both speeds, but contact still occurs. The same wall contact reproduces with unchanged main at its original effort. Collision prevention remains an existing obstacle-handling defect owned by belakons / #96; no obstacle threshold or avoidance algorithm was changed under #98. A 3 m/s wall approach can still crash despite override activation. This limitation must be reviewed independently and is not described as passing collision avoidance.
