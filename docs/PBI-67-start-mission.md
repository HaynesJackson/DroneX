# PBI #67: independent Start Mission

Based on archive/main 8c80a645. No #59 review token or #61 telemetry component is
required: any configuration accepted by the existing POST /mission and still
ready may start. The new POST /mission/start takes a JSON object, returns 202
for a queued request, rejects non-ready/duplicate/busy requests, and serializes
configuration and command admission. Only the controller changes searching.

The existing UI gains Start and status/check controls. Motors/tasks/detection
wait for explicit Start. Original post-start flight and task behavior is retained.
No coverage-grid, detector-confirmation, schema or search-zone implementation is
added. Existing Start Search remains its baseline TODO and is not relabelled.

Run `python -m unittest discover -s tests -p 'test_pbi67*.py' -v` and
`node --test tests/pbi67-start.test.cjs`. Dependencies are the existing Flask,
Flask-CORS and NumPy. Tests execute real routes and Mavic.run with fake devices.
Actual Webots physics/inference remains unverified. The new Start endpoint
rejects foreign browser origins; existing unrelated CORS behavior is unchanged.
