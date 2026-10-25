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


Our product is a simulated drone system for backcountry environments. An operator can assign tasks to a drone watch it can assign tasks to a drone flying through realistic terrain, watch it carry them out, and issue new commands while it flies. The simulation models flight physics and renders the environment visually, so the operator sees the drone's behavior as it would play out in the field, without physical hardware. 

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
