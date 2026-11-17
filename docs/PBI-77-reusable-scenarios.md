# Reusable scenarios (#77)

Save Scenario stores a named complete effective configuration in browser localStorage under dronex.scenarios.v1. GET /mission now includes the backend DEFAULTS so blank form fields are saved with their actual default values. There is no second mission API, database or mission submission during save/load.

Format: {"version":1,"scenarios":[{"name":"Example","mission":{...complete mission fields...}}]}. The snapshot contains LKP, elapsed minutes, all person details/destinations/notes, both weather values, starting position, flight limit, detection range, travel speed and camera FOV. Loading maps every field back into the editable form. Submit and Start remain explicit separate actions. Save/load do not alter accepted or active missions.

Names are trimmed and unique without case distinctions. Existing names are never overwritten. Invalid records are hidden with a warning and preserved when saving valid records. Unsupported versions/corrupt storage are reported without replacing stored data. Shape/type validation prevents malformed snapshots; full map, range and choice validation remains on the existing POST /mission submission path. Browser storage errors are shown. Saved snapshots are local to the browser profile and origin; private browsing and clearing site data can remove them.

## Verification

Automated: node --test tests/pbi77-scenarios.test.cjs exercises all fields, explicit defaults, a recreated interface/storage instance, editing/submission, active-mission isolation, duplicate names, malformed snapshots and storage failures.

Manual: in Webots, submit a mission with custom LKP/person/destinations/weather/speed/FOV and some blank defaults. Save it under a unique name. Refresh or close/reopen http://127.0.0.1:5000 in the same browser profile, select the scenario, and Load. Check every restored value including explicit defaults, both characteristics and destination rows. No /mission POST or /mission/start request should occur in browser Network until you explicitly submit/start. Edit a field, submit and check GET /mission. Reset Webots and repeat with the saved scenario to demonstrate reuse. Save/load while a mission is active must change only the form and leave /state and GET /mission unchanged.

The closed #59 review/confirm workflow is absent in current main. This PBI preserves the current explicit Submit workflow and does not implement #59. Live Webots reuse still needs demonstration before closure.

## Corrective verification

The real Playwright/Chromium test passes Save, Refresh, Load, browser-profile close/reopen, editing and explicit submission. It checks default and custom values, no POST on load, and that an invalid stored record is reported while a valid scenario survives. This uses deterministic HTTP fixtures, not simulated claims of Webots behavior. No scenario implementation defect was found. The characteristic default fixture now follows the measured backend default of 0.5 m/s; explicit older saved values are preserved. Full project-world reuse evidence is recorded separately.
