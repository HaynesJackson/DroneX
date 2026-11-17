# Sprint 3 corrective verification

## Source and compatibility

All four existing PRs remain stacked drafts: #127 (#102), #128 (#98), #129 (#77), #130 (#60). Main was inspected at ad7b50ea972baf85da22f888a2e69bb8cb295252. No PR was merged, no issue closed and no independent reviewer or CI approval is claimed.

Camera/Save preparation ran at 07aacfc1f64baf2b44ba1f9d683c9e5d62d4d780. The subsequent 5211a6a correction changed only the scenario test fixture; controller and world bytes were identical. Final integrated testing used a fresh detached Git worktree of feature/pbi-60-operator-usability at **5211a6ae6f20f40eacda3cc0d4ec0cc198e86324**, including all four implementations. The final evidence update changes documentation only. Tracked world and controllers were clean before and after testing.

- Installed **Webots R2025a**, matching #VRML_SIM R2025a.
- Opened system/worlds/mavic_2_pro.wbt inside the fresh checkout, not main or the user's older Downloads project.
- World SHA-256: 5c12f7e4e26d82c90a27e79fdf8cb4d7bc5806460b60bb87cf716bbda4491015.
- Confirmed #128's Camera Zoom and 20/90-degree bounds.
- Git LFS model: 139902255 bytes, SHA-256 27fccbb2ed9bc78508b9e1758f3e6fa684d4140e75b6a70c2d5d3c206c482653. The older local model did not match this revision; the correct object was fetched into the fresh checkout before final tests. Earlier working-copy observations are superseded.
- Python 3.14 with real pyproj 3.8.0, Flask, NumPy, Shapely, NetworkX, OpenCV, RF-DETR and Torch. Actual map supervisor and detector model initialized. Test dependencies used an isolated directory without weakening project requirements.

The original local project and its uncommitted changes were not overwritten. An external temporary hook isolated HTTP on 127.0.0.1:5010 and exposed read-only GPS/camera snapshots. It called original set_position and changed no flight, detection, physics, world or tracked controller code. Browser checks used existing CDN assets, Leaflet and the real API; tile downloads were omitted.

## Automated checks

- Complete Python discovery: **18 passed**, including real projection, missing/invalid/recovered telemetry, atomic mission rejection, characteristics and existing Start tests.
- Complete JavaScript suite: **24 passed**, including realistic pending detections, second-investigate prevention, found wording, scenarios, marker recovery and existing Start behavior.
- Actual browser/Alpine regression tests/browser_operator_smoke.py passed actual Start, Investigate, Confirm, Reject, Save and Load clicks, persistent profile reopen, complete/default restoration, edit/explicit submit, corrupt-record preservation, Leaflet movement and simulated heartbeat recovery. No page errors. Its deterministic HTTP fixtures are not physical detector evidence.
- Python syntax and git diff --check passed.
- Separate backend repairs: #131 has **7 passing** focused tests; #132 has **4 passing** tests. Neither is included in the four-PBI stack.

Reproduce with project dependencies plus Playwright:

~~~text
python -m unittest discover -s tests
node --test tests/*.test.cjs
python tests/browser_operator_smoke.py --browser-executable <Chromium executable>
python tests/run_webots_characteristics_probe.py --webots <Webots executable>
python tests/run_webots_characteristics_probe.py --webots <Webots executable> --low-speed 1 --high-speed 3
~~~

## Executed Webots checks

Actual team world, rendered interface and live API:

1. Submit 0.5 m/s with FOV 30, then 80 degrees. Actual camera.getFov returned 30/80. Both images were 400x240 and differed, with mean absolute pixel change 57.338017. Slight initial settling means this was not a perfectly identical-pose comparison.
2. Invalid mission input retained the accepted mission. Automated API tests additionally cover field-specific rejection and atomic construction failures.
3. Save a named scenario with custom values and defaults, with no mission POST. Close browser and restart world. Reopen and Load: speed 0.5, FOV 80 and default max-flight 30 restored. Loading sent no POST and did not start a mission. Edit elapsed time to 2, explicitly Submit and verify real accepted configuration.
4. Click Start without manual zones. Observe searching/patrol, actual destination and local movement, moving Leaflet marker and a live 400-pixel camera image.
5. Click Investigate at local (-10,10), radius 5 m, timebox 3 s. Observe processed/plan_updated and investigating state/task with suspended patrol. After timebox, searching/patrol and previous destination returned. Second investigate was disabled.
6. Pause actual Webots through native toolbar. Interface reported Disconnected / Stalled and removed marker. Resume: Connected and marker recovered automatically.
7. Actual GPS [37.83597706084625,-119.49156595019623] matched /state.position_wgs84 [37.835977060846254,-119.49156595019623], about 7.1e-15 degrees latitude error and zero longitude error. Local position remained [-35.65316615375923,21.947558076120913,46.485773009245754].
8. Real /coverage progressed from 0 to 0.3 percent (29 non-unseen cells at the sampled point), then 0.7 percent. A fresh browser displayed State: searching, Task: patrol, Destination: -30, 20 and Search progress: 0.7%, matching the actual endpoint, without page errors.

Full workflow browser run exited successfully without page errors. Compact evidence is in verification/sprint3-webots-results.json. A separate coverage-display check initially opened while Webots was paused and correctly showed stalled status. A later page load timed out while loading assets. After native resume and reopening the cached disposable profile, the check passed. These earlier attempts are not counted as passes.

### Speed correction and measurement

The prior probe omitted WorldInfo damping required by the team world. With linear/angular damping 0.5 restored, the old fixed -1 cap could not reach higher advertised speeds. #128 scales existing forward effort with bounded velocity-error feedback, preserving navigation, yaw, turning and final obstacle override. Default 0.5 retains original initial -1 effort; explicitly saved 1 remains 1.

R2025a straight-flight fixture, actual Mavic loop, matched damping and 96 cruise samples per segment:

| Requested m/s | Measured horizontal mean m/s | Signed error m/s |
| --- | --- | --- |
| 0.5 | 0.511009 | +0.011009 |
| 1.0 | 0.991707 | -0.008293 |
| 2.0 | 1.943928 | -0.056072 |
| 3.0 | 2.913293 | -0.086707 |

FOV 30/80 also applied in the fixture. These are measured errors, not approved tolerances or proof of equivalent behavior across terrain, turns and obstacles.

## Corrections and remaining ownership

#130's introduced detection gating, second-investigate admission and premature "Mission ended" regressions were corrected. Decisions use actual pending evidence in active states. Found says "Person confirmed. Awaiting mission completion." Same-origin endpoints prevent nested camera/detection components addressing unrelated local instances. A lost connected-state test fixture line was restored; all 24 JavaScript tests passed afterward in the fresh checkout.

| Area | Verified / remaining work |
| --- | --- |
| #102 | Actual GPS conversion, marker, task/destination, coverage API and pause/recovery verified. #71 heatmaps were not duplicated. |
| #98 | Validation, round-trip, rejection persistence, camera changes and four measured speeds verified. Haiden / Shubham should review navigation/avoidance, terrain/obstacles and acceptable speed error. |
| #77 | Browser persistence, complete/default restoration, edit and explicit submission verified, including actual world restart. Awaiting independent review. |
| #60 | Start, receipt versus processing, investigate/resume, camera and recovery verified. Confirm/Reject clicks pass browser fixtures; physical detector decisions remain unverified. |
| Jackson / #70 | Separate draft #131 adds missing snooze, pending/found hold, evidence ID/confidence, repeat suppression and rejection recovery. Owner must verify drift and full contract. Stabilization is not exact position hold or landing. |
| Jackson / #84 | Separate draft #132 adds backend interrupt admission, pending-slot protection and handler race recheck. Remaining #84 task/modifier work is not implemented here. |
| #73 / #85 owners | Prioritize/exclude backend commands are absent. UI says unavailable; implementation remains separately owned. |
| #75 owner | Return/landing and final completion remain separate. Found is not presented as mission completion. |
| #59 owner | Closed issue lacks Review/Edit/Confirm in current main. Separate defect documented; its entire workflow was not added to #60. |

Physical detection/rejection/recovery and high-speed obstacle checks are not claimed passed. No bug was hidden by changing the team world.

## Exact remaining manual checks

Use a new checkout of feature/pbi-60-operator-usability, Git LFS weights, Webots R2025a and project Python dependencies. Open that checkout's system/worlds/mavic_2_pro.wbt. Additional detailed steps are in PBI-60-operator-usability.md and PBI-98-drone-characteristics.md.

1. On identical straight patrol legs after climb/acceleration, measure GPS displacement / simulation time for 0.5, 1, 2 and 3 m/s. Agree acceptable error with navigation owner, then repeat turns, terrain and physical obstacles. Verify obstacle override and task/destination progress.
2. At fixed stationary pose compare camera at 30/80 degrees. Independently check normal FPS/toggle and map reset.
3. Exercise real detector alerts. Confirm and reject separately. Inspect processed/no-change feedback, evidence ID/confidence, pending hold/drift, rejection resume and repeat suppression after found. Original backend gaps remain in the four-PBI stack. Evaluate #131/#132 in a separate review integration checkout after owner review.
4. Review focused diffs in order #127, #128, #129, #130. Retarget remaining PRs after predecessors merge. No force push or merge occurred.

## Resumed verification

A fresh checkout of the current top branch at 56f8ab9a22ce98b709a5061ec29a02a33754750a was used. Webots again reported R2025a; the world and Git LFS model hashes still matched the record above. No tracked world/controller code was changed.

The actual browser and live API passed these additional checks:

- Set the camera slider to 30 FPS and verify /camera/settings returned enabled=true, fps=30. This verifies setting application, not a measured delivery-rate guarantee.
- Disable the live feed, verify the image was removed and /camera/settings returned enabled=false.
- Re-enable the feed, verify a live image with naturalWidth 400, then restore FPS 5 and enabled=true.
- Zoom the actual Leaflet map, click Reset View, and verify the terrain boundary path returned to its original geometry.
- No JavaScript/Alpine page errors occurred in this run.

An additional actual-world mission requested 3 m/s, FOV 80, and started through the normal API. The last retrieved interim record contained 176 samples across 36.024 simulation seconds, with destination [-30,20], position [-25.307103817991447,11.629518853034824,48.66708337898964], zero obstacle flags and no pending detector alert. The estimated maximum horizontal interval speed in those interim samples was about 1.425 m/s; the straight-fixture 2.913 m/s result must not be treated as proof that this terrain/turning route achieves the requested speed.

The computer environment then became unavailable. The final navigation result could not be retrieved and the run is **interrupted, not passed**. No physical obstacle response or real detector Confirm/Reject/recovery is claimed verified. Exact source/result summaries available before disconnection are retained in verification/sprint3-resumed-results.json. The owned Webots test process had PID 18576; shutdown could not be confirmed after losing the environment.

Remaining checks: complete the full-world route and high-speed obstacle test, agree speed-error expectations with the navigation owner, compare FOV at a fixed stationary pose, and exercise physical detector decisions/recovery with the separately owned backend repairs. The camera FPS/toggle and map-reset checks themselves are now verified.

## Final acceptance verification and confirmed correction

The latest criterion-by-criterion assessment is [SPRINT3-acceptance-status.md](SPRINT3-acceptance-status.md). New compact evidence is [verification/sprint3-final-results.json](verification/sprint3-final-results.json). Earlier interrupted-run entries above are historical and have now been superseded where noted here.

### Recovery and source

PID 18576 and its previous test Webots process were absent on recovery. Only newly launched, recorded test process trees were stopped; final process inventory found no remaining Webots process. The original Downloads project was untouched.

Testing began from clean top-branch checkout 24e9592 with the same R2025a world/model hashes recorded above. A read-only observer called original steering/position/avoidance methods and logged actual GPS velocity, simulation time, target altitude, heading, task state and before/after override outputs. Fast simulation was used for motion; real-time mode was used for detector decisions. OMP/MKL worker counts were set to 2 for test runtime performance, with the actual detector model and inference unchanged.

The sole production correction was #98's high-speed startup guard, commit 9e7222a776426b8d0278cd74d50e25e7cb633e51. It was merged normally up #129/#130. The tested candidate adapter blob c59f233ca5e04f9ba3822420528be9a7dcc7969c exactly matches the published code. No navigation, yaw, waypoint, obstacle, camera, world or detector code was changed in the four-PBI stack.

### Speed, startup and obstacle results

Actual normal patrol runs completed over 260 simulation seconds per requested setting. The short route at 3 m/s did not sustain a straight heading; it turned and spent substantial time near waypoints. Low route speed alone was not treated as a defect.

Long transit through the existing command endpoint separated straight flight from those effects. Using actual GPS velocity and Webots time, straight transit means were 0.509787 m/s for requested 0.5 and 2.829817 for requested 3 before the startup correction. Analysis bins (heading error <0.15 rad, distance >5 m, not climbing/avoiding) describe samples; they are not KR tolerances.

A separate aligned-from-rest case exposed a genuine #98 defect: immediate -6 forward effort at 3 m/s overturned the actual drone (absolute roll 3.10 rad). The corrected adapter retains original initial effort and allows stronger effort as measured forward speed increases. Default 0.5 behavior and steady high-speed effort remain unchanged. Corrected actual-world aligned flight stayed upright (maximum absolute roll 0.008781 rad), reached its destination and had straight-sample median 2.819966 m/s. The mean 2.582439 includes acceleration/terrain effects.

Focused checks after changing the adapter:
- Six unit/validation/adapter tests passed, including the new high-speed startup regression.
- R2025a equal-setting 3/3 probe passed from rest, with measured window means 2.772833 and 2.913293 m/s.
- Modified-controller 0.5/3 probe passed, with means 0.511009 and 2.913290 m/s.
- The actual-world failing aligned-start case passed with the exact corrected adapter.
- Previously successful unrelated JS, storage, API and connection tests were not repeated.

A physical wall was added only to a separate flat test fixture, not the team world. The real lidar activated and existing override returned zero pitch and +/-0.4 yaw at both speeds. Collision prevention nevertheless failed. The same wall contact occurred with exact unchanged main ad7b50e at its original -1 effort, proving a pre-existing #96 limitation. With corrected 3 m/s startup, wall contact can still result in a crash. Do not report collision avoidance as passed; belakons owns #96. No obstacle algorithm/threshold was changed here.

**Conclusion:** #98's full-world configurable-speed behavior is acceptable after the confirmed startup correction. General collision prevention remains defective under separately owned #96, and no official speed-accuracy tolerance or universal terrain guarantee is claimed. Haiden/Shubham should independently review the adapter correction.

### Remaining camera check

At a settled idle pose, 30/80-degree camera settings produced different real 400x240 images. Maximum position change between observations was about 1.61 micrometres, with angular differences about 1.10e-7 radians or smaller. Mean absolute pixel change was 4.069330. This establishes the outstanding effectively fixed-pose comparison. Already-passing FPS/toggle/reset checks were not repeated.

### Real detector and interrupt integration

A separate detached test-only checkout combined top branch 24e9592, #131 at 858eb76 and #132 at 448e157, without conflicts; integration commit c0ad4ad0cff94a89394d23cec81dd5156e2dbffe was not pushed into any PBI branch. One older unit fixture needed camera/mission stubs for #98's existing camera contract; only that isolated test fixture was adapted. The combined 11 focused repair tests then passed. No repair production code was altered.

Real RF-DETR inference saw the actual simulated person at confidence 0.763033. Separate real-time runs verified:
- Actual alert and annotated snapshot, stable detection ID, paused task advancement and continued stabilization.
- Actual browser Confirm processed the command and entered found_hold, with no new ID in the observed post-confirm interval.
- Actual browser Reject processed the command, returned to searching/patrol and retained the same ID through the observed snooze window.
- Pending navigation interrupt was rejected with HTTP 409 by #132.
- After rejection, actual Investigate resumed patrol with the same saved index and a preserved searched-cell set (37 -> 38).
- The Confirm browser run reported no page errors. Reject processed successfully; its final browser-error assertion was not reached because the subsequent coverage read timed out.

The first post-rejection coverage read timed out. A retry succeeded; the remaining investigate/progress check then passed separately. The earlier timeout is not counted as a passing request.

Five-second pending horizontal drift measured 0.411/0.419 m, while the drone continued climbing toward its altitude target. This verifies task suspension and bounded observed drift only, not exact positional hold or full #70 acceptance. #131/#132 remain separate drafts and neither is present in the four-PBI stack. #70/#84 owners still need to review and integrate their backend changes.

### Independent reproduction

Use the four PRs in stack order and open system/worlds/mavic_2_pro.wbt from the isolated checkout with R2025a and its Git LFS model.

1. Run six focused adapter tests: python -m unittest discover -s tests -p test_pbi98_characteristics_unit.py.
2. Run the added physical startup regression: python tests/run_webots_characteristics_probe.py --webots <executable> --low-speed 3 --high-speed 3.
3. For full-world comparison, submit 0.5/3 m/s in separate launches, Start, and send supported transit to local [150,0]. Log GPS velocity and simulation time separately for straight, turning, climb and near-target segments. The old failure case uses aligned destination [-150,2.46] from launch; the correction should stay upright.
4. For #96, reproduce a separate flat-world fixture with damping linear/angular 0.5, timestep 8, the actual Mavic steering/avoidance loop, and a physical Box wall centred [15,0,10], size [0.5,8,20]. Inspect lidar, override and actual contacts. Main and feature source both contact the wall.
5. For detector decisions, use a separate integration checkout containing #131/#132, the real weights, and real-time simulation. Start promptly at launch with FOV80 so the initial camera sees the actual person. Inspect alert/hold, Confirm and Reject in separate launches, then Investigate/resume/progress. Do not silently add repairs to the four branches.
