# PBI #147 · Guided mission and post-mission review

DroneX opens to mission setup. Create a mission or load a saved scenario, work through Location, Person, Environment and Drone, then review the values and confirm the configuration. Blank inputs use controller defaults. Scenario saving and loading work on the draft. The optional mission name follows the accepted mission in the current browser tab and stays out of the API and saved scenarios.

Ready to Launch shows the accepted inputs, battery and existing probability map. Start remains a separate action. While editing, confirm the draft again or discard the edits to recover the accepted configuration. A refresh uses the controller's state to resume Ready, Live or Mission Complete. Start confirmation, camera, investigation, priority queue, exclusions, clear guidance and detection decisions use the existing interfaces.

After landing, select **Review Mission** from Mission Complete. Review shows whether the person was found, why the mission ended, reported coverage, the completed cells, flight path and events. Coverage measures visits to the 2 m coverage grid. The map uses the existing 10 m probability grid and completed-cell styling. The recorded path is blue and represents sampled positions, so detail between samples may be missing. The application supports the controller's current run. Reload Webots for another mission.

## HTTP compatibility

- The existing /results keys and local path remain. The endpoint adds run_id, mission_state, path_wgs84 and completed_cells. Geographic points use [latitude, longitude]. Completed cells use [row, column]. A missing plan or failed coordinate conversion produces a null value for the affected data.
- /state and /mission include the accepted configuration's run_id. A new accepted configuration receives a fresh ID, even with identical fields. POST /mission also returns the accepted mission object and its ID.
- /state adds recorded simulation elapsed seconds and detection confidence when available. The UI uses the existing battery_percent and low_battery fields.
- The browser verifies that a report belongs to the current terminal run. It rejects a different or unidentifiable report, ignores superseded requests, and offers Retry when a report is unavailable.

## Webots verification

1. Open system/worlds/mavic_2_pro.wbt with the project Python environment, start the simulation, and open http://127.0.0.1:5000. Verify the connection becomes Connected and the setup controls are enabled.
2. Leave the mission name blank for one run. In another run, enter a name and reload during flight. Step through configuration, test an incomplete coordinate pair, save and load a scenario, and verify values survive Back and Next. Confirm the configuration and inspect the accepted inputs on Ready.
3. Edit a Ready configuration and verify Start is unavailable in the wizard. Discard your edits and verify the original inputs on Ready. Start, wait for controller acknowledgment, then check the map, camera settings, battery, coverage, current task, and optional Follow Drone. Pause and resume the simulator and verify stale controls are blocked and recover.
4. Select a cell and verify the selection sends no command. Try priority and exclusion, area selection followed by Apply Area Guidance, clearing guidance and investigation. Verify the original heatmap, completion colors, boundaries and legend against the same mission setup. When a detection occurs, check its snapshot and decision controls. Confirm in one run and reject in another when practical.
5. Complete one run through person confirmation and one through Return to Launch, low battery, or search exhaustion. Check that review appears only after landing. Verify reason, coverage, completed cells, path alignment and event order. Reload after landing, reopen review, and restart Webots to verify the previous report disappears.

## Phase 2 operator workflow

- Create a named or unnamed mission on Welcome, or load a complete saved scenario. Continue Draft retains edits when you return to Welcome. A replacement draft requires confirmation.
- Review has the reusable scenario save action. Edit a section from its card and use Return to Review to go straight back. Confirm Configuration sends the settings. Start Mission is a separate action in the Ready footer.
- Live Mission keeps the camera, detection review and guidance next to the map. The active investigation comes from the controller task. Selecting or locating another cell leaves its target and search plan intact. Read the footer for command status and use Event log for recorded events.
- A possible detection has its own snapshot and model confidence. Open the snapshot to inspect it, then confirm or reject with the controller connected. Confirming a person starts the existing automatic return. Monitor the camera and telemetry until the controller reports Ended.
- The controller projects configured launch, recorded takeoff and last known position from local X/Y metres into Leaflet coordinates. The detection marker identifies the drone's reported location at the detection, which may differ from the person's location.
- Results open only for the ended run and fit the recorded trajectory. The probability heatmap starts hidden. The final grid uses completed, blocked, excluded and prioritized cells from the report. Live selections and current targets are cleared. Elapsed event time uses the recorded mission start. Events without a trustworthy elapsed offset show Unavailable.
- Visited coverage counts the existing 2 m grid. A 10 m search cell is completed after its sweep finishes. A blocked or interrupted sweep can raise visited coverage while leaving the completed-cell count unchanged.

### Real Webots acceptance

Use the May Lake configuration where possible. Keep results and command evidence from each run.

1. Confirm a detection and verify automatic return, ongoing battery and camera updates, landing, and the final successful report.
2. End a mission with Return to Launch and verify a person-not-found result and recorded trajectory.
3. Reject a detection and check the processed outcome, five-second simulation cooldown, and continuation of the task. Exercise priorities, exclusions, area actions, removal, restore, clear and investigation. Let one complete 10 m sweep finish and verify that cell survives into Results.
4. Refresh during an active mission and check stale or interrupted telemetry, command guards, and low-battery return where achievable.

The rendered browser test uses fixture telemetry and records its own command requests. Evidence from it should be labeled as a browser fixture rather than a flight run.
