# DroneX
Drone Simulation and Search

[Github Project](https://github.com/orgs/CS361-2026-Fall-Term/projects/10/views/1)

Member List:

- Jackson Haynes
- Xinzhe Yu
- Conrad Robinson
- Dakota Roth
- Shubham Belakone
- Haiden Taylor
- Alessandra Blank

## Product Goal and User Scenario

### Product Goal


Our product is a simulated search-and-rescue drone system for backcountry environments. An operator can assign tasks to a drone flying through realistic terrain, watch it carry them out, and issue new commands while it flies. The simulation models flight physics and renders the environment visually, so the operator sees the drone's behavior as it would play out in the field, without physical hardware. 

The operator interacts through a control interface that shows the drone's current tasks and allows sending the drone commands during the mission. The drone is autonomous, meaning that the operators attention isn't required in scenarios of physical obstacles such as trees or other mission barriers. The drone will notify the operator upon discovering the missing person. 


Our users consist of:

| User | Role | Specification |
|-------|-----|------------|
| Search-and-rescue operator (primary) | Directs the mission from a ground station | Start a mission from partial information, see what the drone sees and is doing, and redirect it quickly |
| Incident commander / coordinator (secondary) | Responsible for the overall search | A clear mission status and a confirmed find with its location |

### A user scenario (end-to-end)

**Who:** Maria, a volunteer drone operator working at a ground station, with a SAR Coordinator who leads the overall search.

**Maria's goal:** Find Chad Knight, a hiker reported missing at Yosemite National Park, and confirm his location so a rescue team can reach him.

**Context:** Chad did not check in with his friend at the agreed time. The terrain is forested and uneven, with large trees, rock outcrops, and cliffs. The only information is the trailhead where he was last seen and that he was wearing an orange jacket. The SAR Coordinator sends a drone to cover areas that are hard to reach on foot, and Maria operates it.

#### 1. Receives the search assignment and enters the mission
*The SAR Coordinator gives Maria the geofenced search zones, points of interest, the last known location (trailhead), and the target description (orange jacket). Maria enters them in the control interface.*

The system validates the input, rejects incomplete or invalid data with a clear message (for example, a zone with no boundary), and shows the mission as ready.

#### 2. Starts the mission
*Maria starts the mission.*

The drone takes off to search altitude and generates an initial search pattern from the zones, points of interest, and last known location. Mission status changes to *searching*. While flying, the drone avoids obstacles, runs person detection on its camera feed, and reports its position, altitude, and current task to the interface.

#### 3. Receives a new tip
*A witness reports seeing someone in an orange jacket near a creek east of the trail. Maria sends the drone to that location.*

The system accepts the command and acknowledges it. The drone saves its current search, flies to the new area, and searches it, and the interface shows the change of task. If it finds nothing, it resumes the saved search where it left off.

#### 4. Rules out an area
*Ground teams clear one of the zones. Maria tells the drone to stop searching it.*

The system acknowledges the command and removes the zone from the drone's plan, and the route is updated to skip it.

#### 5. Sees an alert
*After a long search, a person lying on the ground is detected.*

The interface shows the detection with a camera snapshot, a confidence level, and the estimated location. Mission status changes to *investigating*, and the drone holds near the location.

#### 6. Reviews the live camera feed
*Maria watches the live feed, confirms the person is Chad, and tells the SAR Coordinator.*

The system marks the mission *found* and records the confirmed coordinates. The SAR Coordinator passes them to the rescue team so they know how to reach him.

#### 7. Ends the mission
*Maria tells the drone to return.*

The drone flies back to its launch point and lands, and the system saves the mission log (flight path, commands sent, detections, and outcome).

**Expected outcome:** Chad is found and identified, the rescue team has his coordinates, and the drone is back safely at its launch point. Maria updated the search twice (a tip and an exclusion) without restarting the mission, and a person made the final decision to confirm the find.

#### Alternative flows
- **False positive:** Maria rejects the detection, status returns to *searching*, and the drone resumes its task.
- **Invalid command:** (for example, a location outside the geofence) The system rejects it with an explanation and the drone's flight is unaffected.
- **Obstacle blocks a requested location:** The drone avoids it and tells Maria if the location can't be reached.
- **Low battery or lost link:** The drone warns Maria and returns to launch, keeping the search state so the search can continue later.

## User Requirements (Operator)

The operator needs to be able to:

- **UR1:** Start a search from partial information (last known location, search zones, and a description of the missing person).
- **UR2:** See what the drone is doing and sensing at any time (position, current task, camera feed).
- **UR3:** Change the drone's instructions during a mission without ending the mission.
- **UR4:** Mark areas as cleared so the drone stops searching them.
- **UR5:** Be alerted when a possible person is detected, and review the evidence before deciding.
- **UR6:** Confirm or reject a detection, so a person makes the final call.
- **UR7:** Get the confirmed location of the missing person to pass up the chain of command.
- **UR8:** Know whether each command was accepted or rejected, and why.
- **UR9:** End the mission and have the drone return safely to its launch point.

## Functional Requirements

### Mission setup
- **FR1:** The system shall accept a mission containing geofenced search zones, points of interest, a last known location, and a target description.
- **FR2:** The system shall validate mission input and reject incomplete or invalid data with an error message that says what is wrong.
- **FR3:** The system shall show the mission as *ready* only after validation passes.

### Autonomous flight
- **FR4:** The system shall take off and climb to the search altitude on operator start.
- **FR5:** The system shall generate an initial search pattern from the zones, points of interest, and last known location.
- **FR6:** The drone shall fly the search pattern autonomously without continuous operator control.
- **FR7:** The drone shall detect obstacles in its path and steer around them, then rejoin its route.
- **FR8:** The drone shall stay inside the geofenced zones.

### Operator guidance
- **FR9:** The system shall accept operator commands while a mission is in progress.
- **FR10:** On receiving a command, the system shall save the drone's current task, perform the new task, and resume the saved task when it finishes.
- **FR11:** The system shall support nested interruptions (a command received while another command is running) and unwind them in order.
- **FR12:** The system shall acknowledge each command as accepted or rejected, with a reason for rejection.
- **FR13:** The system shall let the operator exclude a zone, and shall remove it from the drone's route.

### Detection
- **FR14:** The system shall run person detection on the drone's camera feed during the mission.
- **FR15:** On detecting a person, the system shall alert the operator with a snapshot, a confidence level, and an estimated location.
- **FR16:** The system shall let the operator confirm or reject a detection.
- **FR17:** On rejection, the system shall return to *searching* and the drone shall resume its task.
- **FR18:** On confirmation, the system shall record the person's coordinates and mark the mission as *found*.

### Status, interface, and logging
- **FR19:** The system shall report the drone's state in real time: mission state (idle, searching, investigating, found), position, altitude, current task, and obstacle status.
- **FR20:** The operator interface shall display drone status and the live camera feed.
- **FR21:** The operator interface shall let the operator send commands to the drone.
- **FR22:** The system shall log the flight path, commands, detections, and outcome of each mission.

### Mission end and safety
- **FR23:** The system shall return the drone to its launch point and land on operator command.
- **FR24:** The system shall warn the operator when the drone must return (for example, low battery or lost link) and return automatically if the operator doesn't respond.

### Simulation environment
- **FR25:** The simulated environment shall include terrain, obstacles, and a representation of the missing person.

## Non-Functional Requirements

*Targets marked (TBD) should be agreed with the Product Owner.*

| ID | Category | Requirement |
|---|---|---|
| NFR1 | Responsiveness | A command shall take effect within 2 seconds of being accepted (TBD). |
| NFR2 | Responsiveness | Drone status shown in the interface shall be no more than 1 second old (TBD). |
| NFR3 | Reliability | An invalid or malformed command shall never crash the controller or destabilize the drone. |
| NFR4 | Safety | Obstacle avoidance shall take priority over following the route or any operator command. |
| NFR5 | Accuracy | Person detection shall reach a false-negative and false-positive rate that the operator can rely on (target TBD). |
| NFR6 | Accuracy | The reported location of a detection shall be within 5 meters of the person's actual position (TBD). |
| NFR7 | Usability | A trained operator shall be able to start a mission and send a guidance command in a few steps, without reading documentation. |
| NFR8 | Usability | Error messages shall say what went wrong and what to fix. |
| NFR9 | Maintainability | New command and task types shall be addable without rewriting existing behavior. |
| NFR10 | Portability | The system shall run on the team's supported platforms with documented setup steps. |
| NFR11 | Traceability | Mission logs shall contain enough detail to replay what the drone did and why. |
| NFR12 | Endurance | The system shall support missions lasting several hours of simulated time (TBD). |
| NFR13 | Human control | A person shall make the final decision to confirm a detection. The system shall never declare a find on its own. |

## Definition of Done

A PBI is only done and part of the Increment when **all** of these are true:

1. **Acceptance criteria met:** every acceptance criterion in the GitHub issue is checked off.
2. **Code reviewed and merged:** the work is merged into `main` through a pull request reviewed by at least one other team member.
3. **Tested in Webots:** someone other than the author ran the feature in the Webots world, and it works without errors.
4. **Evidence attached:** a screenshot or short clip of the feature working is posted in the PR comments.
5. **Docs updated:** any setup steps, endpoints, or behavior changes are updated in the README or docs.
6. **Tracked:** the issue is closed and moved to **Done** on the GitHub Project board.

If any item is missing, the PBI stays **In Progress**.
