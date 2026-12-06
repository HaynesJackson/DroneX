const {test} = require('node:test');
const assert = require('node:assert/strict');
const {loadUI} = require('./ui-harness.cjs');
const response = data => ({ok: true, json: async () => data});
test('heartbeat drives live state, task, destination, coverage and recovery', async () => {
    let now = 0, tick = 1, offline = false, coverage = 12.5;
    const {app, events} = loadUI({
        performance: {now: () => now},
        fetch: async url => {
            if (offline) throw Error('offline');
            return response(url === '/coverage' ? {coverage_percent: coverage} :
                {sim_tick: tick, position: [10, 20, 5], position_valid: true,
                 position_wgs84: [37.8, -119.4], mission_state: tick > 1 ? 'investigating' : 'ready',
                 current_task: 'investigate', destination: [11, 21], last_guidance: {status: 'processed'}});
        }
    });
    await app.checkController(); assert.equal(app.controllerStatus, 'connecting');
    now = 500; tick++; await app.checkController(); await new Promise(setImmediate);
    assert.equal(app.controllerStatus, 'connected'); assert.equal(app.missionState, 'investigating');
    assert.equal(app.telemetry.current_task, 'investigate'); assert.equal(app.telemetry.destination[0], 11);
    assert.equal(app.coveragePercent, 12.5); assert.equal(events['dronex-telemetry'].connected, true);
    now = 1600; await app.checkController(); assert.equal(app.controllerStatus, 'stale');
    assert.equal(events['dronex-telemetry'].connected, false);
    now = 3600; await app.checkController(); assert.equal(app.controllerStatus, 'disconnected');
    now = 4100; tick++; coverage = 32; await app.checkController(); await new Promise(setImmediate);
    assert.equal(app.controllerStatus, 'connected'); assert.equal(app.coveragePercent, 32);
    offline = true; now = 4600; await app.checkController();
    assert.equal(app.controllerStatus, 'stale'); assert.equal(events['dronex-telemetry'].connected, false);
    offline = false; now = 5100; tick++; await app.checkController(); await new Promise(setImmediate);
    assert.equal(app.controllerStatus, 'connected');
});
test('missing and invalid coverage does not display fabricated progress', async () => {
    const {app, context} = loadUI({fetch: async () => response({coverage_percent: '50'})});
    await app.refreshCoverage(); assert.equal(app.coveragePercent, null);
    app.coverageCheckedAt = null; context.fetch = async () => {throw Error('missing');};
    await app.refreshCoverage(); assert.equal(app.coveragePercent, null);
});
test('map moves only its own marker and removes it when stale or unavailable', async () => {
    let added = 0, removed = 0, moved = null;
    const map = {setView() {return this;}, on() {}, removeLayer() {removed++;}, remove() {}};
    const marker = {bindTooltip() {return this;}, addTo() {added++; return this;}, setLatLng(p) {moved = p;}};

    const {registrations} = loadUI({
        L: {
            map: () => map,
            tileLayer: () => ({addTo() {}}),
            circleMarker: () => marker
        },
        DroneXGrid: {
            mount: async () => ({
                destroy() {}
            })
        },
        fetch: async () => ({ok: false})
    });

    const component = registrations.mapComponent(); component.$refs = {mapContainer: {}};
    await component.initMap();
    const detail = {connected: true, telemetry: {position_valid: true, position_wgs84: [37, -119]}};
    component.updateDrone(detail); assert.equal(added, 1);
    detail.telemetry.position_wgs84 = [38, -118]; component.updateDrone(detail);
    assert.deepEqual(moved, [38, -118]); assert.equal(added, 1);
    component.updateDrone({...detail, connected: false}); assert.equal(removed, 1);
    component.updateDrone({connected: true, telemetry: {position_wgs84: null}}); assert.equal(added, 1);
    component.updateDrone(detail); assert.equal(added, 2);
    component.destroy(); component.updateDrone(detail); assert.equal(added, 2);
});
