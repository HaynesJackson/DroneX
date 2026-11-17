# Live geographical monitoring (#102)

GET /state retains local Webots ENU position [x,y,z] in meters and adds position_valid and position_wgs84 [latitude,longitude]. Before the first valid sensor reading, during invalid GPS, or while map metadata is unavailable, the geographical position is null. The converter uses the live supervisor map reference, including the projected-map offset. Navigation coordinates are unchanged.

The existing #61 poll feeds the marker and mission monitoring panel. The marker is a separate Leaflet layer and leaves the terrain outline and future #71 heatmaps alone. Stale, disconnected and invalid positions remove the marker; updates resume automatically. Search progress uses /coverage once per second while connected, without drawing a heatmap. Existing #70 detection and #74 feedback are retained.

## Verification

Automated: python -m unittest discover -s tests; node --test tests/*.test.cjs.

Manual Webots: open system/worlds/mavic_2_pro.wbt, run its controllers, and open http://127.0.0.1:5000. Submit a valid mission and start it. Compare /state local position against /state position_wgs84 and the marker at the terrain boundary; the marker should move without refresh. Watch task/destination during an investigate command and coverage percentage as cells are searched. Pause simulation for at least 3 seconds: the existing status should become stale then disconnected and the live marker should disappear. Resume: it should return at the new position. Temporarily make terrain_grid.json unavailable: geographical position should become null, with local telemetry intact; restore it and confirm recovery. Confirm camera, detection and guidance feedback remain visible.

Live Webots demonstration and independent team review are required before closing #102.

## Corrective verification

The complete 18-test Python suite now runs with actual pyproj 3.8.0. Both geographical tests pass, including real conversion round-trips. The recovered-origin assertion uses floating-point comparison at 10 decimal places instead of exact equality; no production coordinate calculation was changed. The real-browser fixture test also verifies an actual Leaflet marker moving, stale removal and recovery without reload. Full project-world observations are recorded in the corrective verification report/PR description.
