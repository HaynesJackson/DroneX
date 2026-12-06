const {test} = require('node:test');
const assert = require('node:assert/strict');
const {loadUI} = require('./ui-harness.cjs');
test('speed and FOV use existing form payload with correct defaults and units', () => {
    const {app, html} = loadUI();
    assert.equal(app.buildPayload().drone, undefined);
    app.form.drone.speed_mps = '0.5'; app.form.drone.camera_fov_degrees = '80';
    const payload = app.buildPayload();
    assert.equal(payload.drone.speed_mps, 0.5);
    assert.equal(payload.drone.camera_fov_degrees, 80);
    assert.ok(app.findAppliedDefaults({}, {}).includes('drone.speed_mps'));
    assert.ok(app.findAppliedDefaults({}, {}).includes('drone.camera_fov_degrees'));
    assert.ok(html.includes('Travel speed (m/s)'));
    assert.ok(html.includes('Camera field of view (°)'));
    assert.ok(html.includes('Supported range 0.5–3 m/s'));
    assert.ok(html.includes('Supported range 20–90°'));
});
