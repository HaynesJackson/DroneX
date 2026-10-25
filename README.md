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

DroneX is a simulated search-and-rescue drone system in which a human operator starts, guides, and completes a missing-person search together with an autonomous drone, in a realistic 3D environment.

The operator gives the system what is known about the missing person (last known location, a description, or a piece of clothing). The drone then flies an initial search pattern on its own, detecting obstacles and people as it goes. When new information arrives mid-mission, the operator updates the drone’s instructions without stopping the mission, and the drone changes course, then continues the search until the person is found or the mission ends.

The desired future state for this system is an operator can run a complete search-and-rescue mission in simulation, from the first piece of information to a confirmed find, and trust the drone to fly safely and report accurately while keeping the final decisions.

Our users consist of:

| User | Role | Specification |
|-------|-----|------------|
| Search-and-rescue operator (primary) | Directs the mission from a ground station | Start a mission from partial information, see what the drone sees and is doing, and redirect it quickly |
| Incident commander / coordinator (secondary) | Responsible for the overall search | A clear mission status and a confirmed find with its location |

### A user scenario (end-to-end)

Who: Maria, a volunteer search-and-rescue operator at a ground station.

Maria's Goal: Find a hiker reported missing and confirm their location so a ground team can reach them.

Context: A hiker has not returned from a trail in forested terrain area with scattered buildings and vehicles. The only information is the trail head where the hiker was last seen, and that they were wearing a red jacket. Maria the must use the simulated drone to search before sending a ground team.

#### 1. Opens the operator interface and enters the mission
*Last known location (trailhead), search area, and the target description (red jacket).*

System validates the input, rejects incomplete or invalid data with a clear message, and shows the mission as ready.

#### 2. Start the mission.

The drone takes off to search altitude and generates an initial search pattern from the last known location and area, and mission status changes to searching.

#### 3. Receives a new tip
*A witness saw someone in a red jacket near a creek east of the trail. Sends a new location to the drone.*

The system accepts the command and acknowledges it. The drone saves its current search and flies to the new area, and the interface shows the change of task.

#### 4. Sees an alert
*A person was detected.*

Shows the detection with a camera snapshot, a confidence level, and the estimated location, and mission status changes.

#### 5. Reviews the snapshot
*Confirmation it is the missing hiker*

Marks the mission found, holds the drone over the location, and records the coordinates for the ground team, mission __over__.
