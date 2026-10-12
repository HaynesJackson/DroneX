# S13 Spike Notes - PART 1 (Global)

This spike tests global path planning for a Webots drone controller using a simple lawnmower scan pattern.

## What was completed

- Added a waypoint-following controller that flies a repeating zig-zag route.
- Used the existing GPS, IMU, and gyro feedback already available in the Mavic controller.

## Issues encountered

- The controller is intentionally simple and does not adapt to obstacles or new map data.
- The drone needs time to stabilize so it can be messy when pathing to the next waypoint. This can be fixed with better a flight controller. 

## Lessons learned

- We will need some means of setting the GPS bounds of the area to be searched in order to generate a global flight path.
- A lawnmower path is easiest to test as a repeating rectangle with evenly spaced lanes, but a spiral or other search pattern could be viable.

# S13 Spike Notes - PART 2 (Local)

This spike tests local path planning using LiDAR point cloud sensing for obstacle detection and a simple detour behavior.

## What was completed

- Added a `Lidar` node to the drone in the S13 world (`cameraSlot`) and enabled point cloud output.
- Updated the S13 patrol controller to read LiDAR point cloud data and read front obstacle distance.
- Added basic avoidance logic:
	- If an obstacle appears in a frontal cone under a trigger distance, the drone initiates an avoidance maneuver.
	- The detour turns the drone 90 degrees right or left and flies forward before turning back to check if the obstacle is gone. The pa

## Issues encountered

- Point cloud data can include noisy points so tolerances need to be fine tuned to prevent takeoff or other unique situations from triggering the avoidance.
- Purely reactive local avoidance can produce conservative or inefficient paths due to the slow and messy nature of the flight controller.
- The avoidance behavior depends on threshold tuning (`trigger`, `lateral offset`, `forward offset`) and will certainly need adjustment if world geometry is more complex.

## Lessons learned

- A simple frontal-cone distance check from LiDAR point cloud is enough to demonstrate local obstacle sensing, but a fully mounted 360 lidar might make for easier object clearance.
- Temporary waypoint injection is an ineffective but low-complexity strategy for route-around-and-rejoin.

