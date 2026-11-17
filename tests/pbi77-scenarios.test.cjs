const {test} = require('node:test');
const assert = require('node:assert/strict');
const scenarios = require('../system/controllers/mavic2pro_patrol/static/scenarios.js');
const {loadUI} = require('./ui-harness.cjs');
const defaults = {
    last_known_position: [0, 0], minutes_since_seen: 0,
    person: {age_group: 'unknown', mobility: 'unknown', physical_condition: 'unknown',
        mobility_limitations: 'unknown', familiar_with_area: 'unknown', possible_destinations: [], notes: ''},
    weather: {since_disappearance: 'clear', current: 'clear'},
    drone: {start_position: [0, 0], max_flight_minutes: 30, detection_range: 20, speed_mps: 0.5, camera_fov_degrees: 45}
};
const memory = () => {
    const items = new Map();
    return {getItem: key => items.get(key) ?? null, setItem: (key, value) => items.set(key, value)};
};
const plain = value => JSON.parse(JSON.stringify(value));

test('save custom/default snapshot, recreate UI, restore every field, edit and submit', async () => {
    const storage = memory(); let calls = 0, submitted;
    const fetch = async (url, options) => {
        calls++;
        if (options?.method === 'POST') {
            submitted = JSON.parse(options.body);
            return {ok: true, json: async () => ({status: 'accepted', mission_state: 'ready'})};
        }
        return {ok: true, json: async () => ({mission_state: 'ready', mission: submitted || defaults, defaults})};
    };
    const first = loadUI({DroneXScenarios: scenarios, localStorage: storage, fetch}).app;
    first.missionDefaults = defaults;
    first.form.last_known_position_x = '-45'; first.form.last_known_position_y = '15';
    first.form.minutes_since_seen = '12';
    first.form.person = {age_group: 'adult', mobility: 'medium', physical_condition: 'fair',
        mobility_limitations: 'minor', familiar_with_area: 'yes', possible_destinations: [{x: '20', y: '-30'}], notes: 'Blue coat'};
    first.form.weather.current = 'fog';
    first.form.drone.speed_mps = '2'; first.form.drone.camera_fov_degrees = '80';
    first.form.drone.start_position_x = '2'; first.form.drone.start_position_y = '3';
    first.form.drone.max_flight_minutes = '24';
    const expected = scenarios.effectiveMission(first.buildPayload(), defaults);
    first.scenarioName = 'Forest search'; first.saveScenario();
    assert.equal(first.scenarioError, false); assert.equal(calls, 0);
    const second = loadUI({DroneXScenarios: scenarios, localStorage: storage, fetch}).app;
    await second.fetchMissionState();
    second.controllerStatus = 'connected';
    assert.deepEqual(plain(second.savedScenarioNames), ['Forest search']);
    const beforeLoadCalls = calls;
    second.selectedScenario = 'Forest search'; second.loadScenario();
    assert.equal(calls, beforeLoadCalls); assert.equal(second.missionState, 'ready');
    assert.deepEqual(plain(second.buildPayload()), expected);
    second.form.drone.speed_mps = '1.5';
    await second.submitMission();
    assert.equal(submitted.drone.speed_mps, 1.5);
    assert.equal(second.missionState, 'ready');
    assert.equal(submitted.drone.detection_range, 20);
    assert.equal(submitted.weather.since_disappearance, 'clear');
    assert.equal(second.submitStatus, 'success');
});
test('default-only scenario stores explicit effective values and prevents overwrites', () => {
    const store = new scenarios.ScenarioStore(memory(), defaults);
    store.save('Defaults', {});
    assert.deepEqual(store.load('Defaults'), defaults);
    assert.throws(() => store.save(' defaults ', {minutes_since_seen: 90}), /already exists/);
    assert.deepEqual(store.load('Defaults'), defaults);
    assert.throws(() => store.save('', {}), /name/);
});
test('saving and loading never change or submit an active mission', () => {
    const storage = memory();
    const {app} = loadUI({DroneXScenarios: scenarios, localStorage: storage, fetch: () => {throw Error('No network allowed');}});
    app.missionDefaults = defaults; app.missionState = 'searching'; app.scenarioName = 'Active draft';
    app.saveScenario(); app.form.drone.speed_mps = '2'; app.loadScenario();
    assert.equal(app.missionState, 'searching'); assert.equal(app.form.drone.speed_mps, '0.5');
});
test('corrupt, outdated, partial and invalid snapshots are safe and retain stored data', () => {
    for (const raw of ['bad JSON', JSON.stringify({version: 2, scenarios: []})]) {
        const storage = memory(); storage.setItem(scenarios.KEY, raw);
        const store = new scenarios.ScenarioStore(storage, defaults);
        assert.throws(() => store.list()); assert.throws(() => store.save('New', {}));
        assert.equal(storage.getItem(scenarios.KEY), raw);
    }
    const storage = memory(); const raw = JSON.stringify({version: 1, scenarios: [
        {name: 'partial', mission: {drone: {speed_mps: 1}}},
        {name: 'bad numbers', mission: {...defaults, minutes_since_seen: 'oops'}},
        null
    ]});
    storage.setItem(scenarios.KEY, raw);
    const store = new scenarios.ScenarioStore(storage, defaults);
    assert.equal(store.list().invalid, true); assert.deepEqual(store.list().names, []);
    assert.throws(() => store.load('partial')); assert.equal(storage.getItem(scenarios.KEY), raw);
    store.save('Valid', {}); assert.equal(JSON.parse(storage.getItem(scenarios.KEY)).scenarios.length, 4);
});
test('storage failures and invalid form data show a useful error', () => {
    const store = new scenarios.ScenarioStore({getItem: () => null, setItem: () => {throw Error('quota');}}, defaults);
    assert.throws(() => store.save('Full', {}), /unavailable or full/);
    assert.throws(() => scenarios.effectiveMission({drone: {speed_mps: 'fast'}}, defaults), /drone.speed_mps/);
    assert.throws(() => scenarios.effectiveMission({person: {possible_destinations: [['x', 2]]}}, defaults), /destinations/);
    const {app} = loadUI({DroneXScenarios: scenarios, localStorage: {getItem() {throw Error('Storage blocked');}}});
    app.missionDefaults = defaults; app.refreshScenarios();
    assert.equal(app.scenarioError, true); assert.equal(app.scenarioMessage, 'Storage blocked');
});
module.exports.defaults = defaults;
