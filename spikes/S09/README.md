# S09: Mission Status Reporting
Owner: Shubham Belakone
Capability: 9. Mission status reporting (PR-04, PR-09)

## Question
Can the drone report its own state using only onboard sensors (GPS, IMU, gyro)?

## Component Tested
Webots GPS, inertial unit, and gyro sensors on the Mavic 2 Pro, read from a Python controller (no supervisor).

## Experiment
Python controller on the Mavic 2 Pro. The drone takes off, flies forward 5 m,
then hovers. It prints a message when its status changes (IDLE, MOVING, REACHED)
and logs position, speed, and distance to mission_log.csv every second.

## Evidence
- controllers/s09_status/s09_status.py
- controllers/s09_status/mission_log.csv
- screenshot.png

## Results
- Status changed IDLE -> MOVING -> REACHED as expected. REACHED at 10.6 s.
- Same results across two runs, so the reporting is consistent.
- Top speed was about 1 m/s. Altitude settled at 1.0 m after a small overshoot.

## What we learned
- Onboard GPS gives enough data to track position and status in real time.
- Webots GPS is not blocked by trees, so this still works when searching low under trees.
- Status flickered between IDLE and MOVING during takeoff because of small bounces.
  Smoothing or a short delay would fix this.
- The drone kept drifting after reaching the goal and ended about 2 m past it,
  so navigation will need braking near the target.

## Decision
Use. Onboard sensors work for status reporting. Add smoothing later.