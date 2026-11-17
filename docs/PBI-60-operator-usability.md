# Operator usability (#60)

The current interface uses its existing configuration, monitoring and mission/guidance panels. The unused Mission ID field, local-only zone editor, file picker, Add Area and Load Zones controls are removed. Both Start buttons use #67 without requiring zones. Configuration and actions are gated by actual mission state, fresh #61 telemetry and pending requests; the handlers enforce the same gates.

The guidance panel exposes the existing #68 investigate endpoint: local X/Y meters, radius in meters and timebox in seconds. No new backend command or area guidance implementation is added. The #74 result is reused: Sending, Received/awaiting controller, Processed/plan updated, Processed/no change, Rejected and Failed have distinct messages. Processed means the handler ran, not that the entire flight task finished. Uncertain network outcomes block automatic replay until the operator explicitly refreshes feedback. Detection Confirm/Reject also use the shared command feedback and require a pending detection.

The accepted mission summary uses GET /mission, not unsent form values. Backend field/terrain errors appear in an error summary as well as individual fields. Invalid numeric text is passed through for rejection instead of parseFloat silently truncating it. Scenario controls, characteristic settings, live marker/progress, camera and detection snapshot remain in place.

## Dependencies and separate defect

- #73/#85: the current command registry has investigate, transit, mission_config, confirm_detection and reject_detection. There is no prioritize/exclude command or active-area endpoint, and no open PR was present when inspected. The UI explicitly says priority/exclusion guidance is unavailable. Their assigned owners must implement and integrate those commands separately.
- #59 is closed but main's form directly posts /mission from Submit without Review/Edit/Confirm. The acceptance criteria preventing submission before Confirm and preserving an editable review summary are unmet. This is a separate defect; #60 does not implement that workflow.
- Stack: #127 (#102), then #128 (#98), then #129 (#77), then this #60 PR. Retarget each remaining PR to main after its predecessors merge.

## Verification

node --test tests/*.test.cjs covers configure/start with no zone, all unavailable action gates, request deduplication, investigate payload, backend rejection, server receipt versus processing, failures/unknown outcomes and detection confirmation. Python regression tests require the complete project dependencies.

Manual Webots:
1. Run the world and connect the UI. Configure and submit. The mission should become ready; either Start button must work without adding zones. Confirm searching only when the controller reports it.
2. Open Mission / Guidance, enter an in-bounds sighting, positive radius and time limit, then Send Investigate. Check Received followed by Processed and the actual controller message. During the task, confirm the state/task/marker change, then resume search when the timebox ends.
3. Attempt invalid coordinates/radius/timebox and a backend-rejected command. Read the correction message. Rapid duplicate clicks must send one request.
4. Pause or disconnect Webots: action controls must disable and the live marker disappear. Resume: controls and monitoring recover.
5. Confirm/reject a real detector alert and verify the shared feedback. Check camera FPS/toggle, snapshot, map reset, live telemetry, scenarios and speed/FOV controls.
6. Check that draft form changes or scenario loads do not change the accepted mission summary or active mission.

## Corrective review

Confirmed regressions in this PR were corrected: decisions now require connected telemetry plus pending evidence in searching/investigating/confirming, without assuming a missing confirming transition; a new investigate request requires searching and no pending evidence/command; found says "Person confirmed. Awaiting mission completion." Endpoints use the current origin, including nested camera/detection components.

The real-browser/Alpine regression passes actual Start, Investigate, Confirm, Reject, Save and Load clicks, profile reopen, malformed storage and Leaflet stale/recovery checks without page errors. Run python tests/browser_operator_smoke.py --browser-executable <Chromium executable>. It uses deterministic HTTP fixtures; full-project results are recorded separately.

Backend blockers are separately prepared in PR #131 (#70) and PR #132 (#84), both based on main. They are not included in this PR. #131 adds missing snooze/recovery, suppresses duplicate/after-found alerts and pauses task advancement while maintaining stabilization; the owner must still check near-location drift. #132 enforces interrupt admission and prevents pending-slot overwrite. Their 7/4 focused tests pass. Neither implements return/landing or final mission completion (#75).

All four PBI PRs remain drafts pending independent review and outstanding physical checks. #59's missing confirmation workflow and #73/#85 area guidance remain separately owned dependencies.
