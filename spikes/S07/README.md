# Spike 07

### Requirement: 

`The drone shall accept and update its search behavior based on operator inputs during a mission.`

## Approach

Using Webots sample drone controller (mavic2pro.c), it already handled the motor mixing and stabilization, so the spike only needed the operator command on top. The operator inputs changes the mode which handles the target position command that is given (in x and y coordinates). The goal for this would be to have command in an array that inform the drone of what to do next, like move over here, search this, or stop. I used:

`MANUAL_HOVER` - Allows the drone to be controlled by the keyboard or stay stationary, key = `H`
`GO_TO_TARGET` - The drone then flies to the given coordinates once this mode is on, key = `G`

## Results

Pressing G initiated the drone to go to the location provided (hardcoded for the example). Pressing H mid flight will cancel it (stop). Distance calculation to waypoint is handy as it allows us to get a radius of a search area and when we want to move on.

## Lessons learned

Case labels must be constants. The world setup will determine coordinates, unless there is a way to calculate an area that is variable to the world, and can be changed with whatever is given, like a percentage of the ground or area. To run:

- Bring the controller into the mavic2pro folder demo.
- Build the controller and check for errors; if no errors run the simulation
- Press G to send the drone to target coordinates (5.0 5.0).
- Press H to cancel anytime.






