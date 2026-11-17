# Sprint 3 final acceptance status

This is the current criterion-by-criterion status after the final verification session. Earlier interrupted runs remain historical evidence, not current blockers. All four PRs remain unmerged drafts; their Definition of Done review/merge steps are intentionally pending.

Status key: **V** = implemented and verified; **I** = implemented but not fully verified; **B** = blocked by another PBI; **F** = failing and requiring correction. Conditional integration evidence does not imply that the separate backend repair PRs were merged.

## #102 / PR #127

| Acceptance criterion | Status | Evidence / limit |
| --- | --- | --- |
| Actual position accurately displayed | V | Actual GPS to local to WGS84 round trip, numerical precision comparison. |
| Marker updates without refresh | V | Actual-world moving Leaflet marker. |
| Map coordinates correspond to Webots | V | Actual GPS comparison; real pyproj tests. |
| State, task and destination reflect controller | V | Actual patrol, investigate and resume values. |
| Coverage percentage updates | V | Actual 0 -> 0.3 -> 0.7% and matching UI; prior tests retained. |
| Detection alerts and guidance outcomes remain visible | V | Actual model alert, snapshot, Confirm/Reject and processed feedback in isolated #131/#132 integration; backend completeness remains #70. |
| Stale/disconnected telemetry identified | V | Native Webots Pause/Resume, marker removal/recovery. |
| Probability visualization, camera and controls preserved | I | Existing camera/map/controls passed; marker layer is independent. Future #71 visualization coexistence still requires its implementation/owner integration. |
| Demonstrated in Webots | V | Actual team world with real map/model/camera. |

Ready for independent review of #102. No known remaining defect in its implementation. Final future-layer integration remains with Jackson / #71; physical detector backend behavior is separately owned.

## #98 / PR #128

| Acceptance criterion | Status | Evidence / limit |
| --- | --- | --- |
| Configure speed and FOV in existing form | V | Existing UI/browser and API results retained. |
| Correct units and supported ranges | V | m/s and degrees, validated 0.5-3 and 20-90. |
| Valid API round-trip | V | Existing GET/POST contract tests. |
| Invalid inputs produce clear errors | V | Existing field-specific tests and actual rejection persistence. |
| Existing missions remain compatible | V | Defaults, legacy payload and atomic acceptance tests; default speed behavior unchanged by final fix. |
| Speed measurably changes movement | V | Actual-world straight transit: about 0.510 vs 2.830 m/s before startup fix; corrected aligned run median 2.820 m/s. |
| FOV changes camera/coverage behavior | V | Actual camera 30/80 readback and images at effectively fixed pose; no camera-footprint calculation exists to change. |
| Values not silently ignored | V | Actual sensor/camera and motion observations. |
| Both demonstrated in Webots | V | Actual team world plus focused physical regressions. |

**Speed conclusion: acceptable for #98's configurable-movement acceptance after correction 9e7222a.** The former implementation was defective for an aligned high-speed start and overturned the actual drone; that startup defect is corrected and physically retested. Requested speed is not promised during turns, acceleration, terrain climbs, near-waypoint steering or avoidance. No official numerical tolerance was invented.

Separate failure: controlled wall contact occurs with unchanged main and the feature controller despite correct lidar/override activation. This is **F for #96**, owned by belakons, not a newly implemented obstacle algorithm under #98. Higher-speed wall contact can still crash the drone. It blocks any claim of successful collision avoidance. Haiden/Shubham's independent flight-adapter review remains required before merging #128.

## #77 / PR #129

| Acceptance criterion | Status | Evidence / limit |
| --- | --- | --- |
| Save a named mission | V | Actual UI Save and storage tests. |
| Persistent after reopening | V | Persistent browser profile close/reopen. |
| Restore every supported field | V | Complete/default snapshot tests and browser checks. |
| Edit loaded scenario | V | Browser edit before explicit Submit. |
| Submit through existing API | V | Actual-world /mission submission. |
| Load does not submit/start | V | No POST on Load, actual-world restart test. |
| Save/load do not change active mission | V | Form-only snapshots, no automatic mission API mutation; guards/tests retained. |
| Invalid data handled safely | V | Corrupt-record warning preserves valid entries. |
| Preserve speed/FOV | V | Explicit custom values and defaults restored. |
| Reuse in later simulation | V | Save, restart actual world, reopen/load/edit/submit. |
| Demonstrated in Webots | V | Actual-world scenario reuse already passed. |

Ready for independent review. No scenario code change or successful test repetition was needed in this session. #59 Review/Edit/Confirm is separately missing and is only a dependency when available; it was not rebuilt.

## #60 / PR #130

| Acceptance criterion | Status | Evidence / limit |
| --- | --- | --- |
| Configure/start without unrelated prerequisites | V | Actual configure/Start without manual zones. |
| Locate/submit supported guidance | V | Existing #68 Investigate UI, actual processed feedback and resume. |
| No misleading unavailable controls | V | Mission ID and local-only zones removed; unavailable area guidance explicitly identified. |
| Disabled controls cannot trigger invalid operations | V | Guard/deduplication regression tests; actual second-interrupt prevention. |
| Clear backend rejection messages | V | Existing rejection tests, actual #132 pending-decision 409 in isolated integration. |
| Distinguish pending/accepted/rejected/processed | V | Existing feedback tests, actual processed decisions/guidance. |
| Understandable state and available actions | V | Actual telemetry; found wording does not imply completion. |
| No false search-zone guidance indication | V | Unconnected zone editor removed. |
| Ready-state Start works | V | Actual Start, prior API/browser tests. |
| Camera/map/telemetry/connection preserved | V | Prior successful FPS/toggle/reset and native recovery checks; not rerun unnecessarily. |
| No duplicate/replacement PBI functionality | V | Focused diff; #70/#84 repairs kept outside the four branches. |
| Complete operator workflow demonstrated | B | Core workflow and real model Confirm/Reject passed in isolated integration. Production end-to-end dependency remains #70/#84 until separate repairs are reviewed/integrated. Precise near-location hold is not certified. |

Ready for independent review of UI changes, with backend dependencies explicit. No additional #60 production correction was needed.

## Separate dependency findings

- #70 / HaynesJackson: actual RF-DETR confidence 0.763033 produced an alert and snapshot. Pending task advancement stopped, the ID remained stable, Confirm entered found_hold and Reject resumed patrol. Horizontal drift over five pending seconds was 0.411/0.419 m; altitude stabilization continued climbing. This is not proof of exact position hold, the full structured detection contract, or indefinite hold. The separate #131 repair remains a draft.
- #84 / HaynesJackson: separate #132 rejected navigation while a decision was pending. After real rejection, Investigate preserved the patrol index and searched-cell set (37 -> 38 cells) and resumed search.
- #96 / belakons: unchanged-main physical wall contact reproduced. The existing threshold/turn override activates but does not guarantee collision prevention.
- #73 / AlessandraAnn and WinterEagle92, and unassigned #85: priority/exclusion backend commands remain absent. #60 documents their unavailability.
- #71 / HaynesJackson: future likelihood/coverage layers require owner integration.
- #75 / belakons: return/landing and final completion remain outside these PBIs.
- Closed #59: Review/Edit/Confirm remains a separate documented defect.

No issue was closed, no PR merged, no shared branch force-pushed, and no independent approval is claimed.
