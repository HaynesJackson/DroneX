# Spike 02

### Requirement: 

`The drone shall execute a search plan based on initial information provided.`

## Approach

The controller was extended from S07 to navigate through a predefined sequence of GPS waypoints. The drone moves toward each waypoint, advances to the next after reaching its target, and reports when the entire route has been completed.

## Results

The test demonstrated that autonomous execution of a predefined search route is feasible. The drone can navigate through multiple waypoints without requiring continuous operator input, providing a foundation for executing initial search plans.

## Lessons learned

The current route uses manually defined waypoint coordinates. Future work could generate waypoints automatically from a defined search area and investigate navigation around obstacles.





