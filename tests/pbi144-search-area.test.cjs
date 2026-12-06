const {test} = require('node:test');
const assert = require('node:assert/strict');
const {loadUI} = require('./ui-harness.cjs');
const {plausibleKeys, withHolesFilled, boundarySegments, probabilityStyle} = require('../system/controllers/mavic2pro_patrol/static/grid-overlay.js');
const reply = (data, status = 200) => ({ok: status < 400, status, json: async () => data});
// The UI runs in a vm context, so compare as JSON instead of by prototype.
const sent = (events, expected) => assert.equal(JSON.stringify(events['dronex-search-area']), JSON.stringify(expected));

// Unit square corners [SW, SE, NE, NW] as [lat, lon] = [row, col] offsets.
const corners = (row, col) => [[row, col], [row, col + 1], [row + 1, col + 1], [row + 1, col]];

test('probability shading runs from yellow (lowest) to red (highest)', () => {
    assert.equal(probabilityStyle(0).fillColor, 'hsl(60, 85%, 45%)');
    assert.equal(probabilityStyle(0.5).fillColor, 'hsl(30, 85%, 45%)');
    assert.equal(probabilityStyle(1).fillColor, 'hsl(0, 85%, 45%)');
});

test('enclosed zero cells (like a lake) are not outlined, edge-connected ones are', () => {
    // 3x3 ring of plausible cells around a zero center: the center is a hole.
    const ring = new Set(['0:0','0:1','0:2','1:0','1:2','2:0','2:1','2:2']);
    assert.ok(withHolesFilled(ring, 3, 3).has('1:1'));
    assert.equal(boundarySegments(withHolesFilled(ring, 3, 3), corners).length, 12);
    // Same ring in a 4x4 grid with a gap to the outside: the zero center stays outside.
    const open = new Set(['0:0','0:1','0:2','1:0','2:0','2:1','2:2']);
    assert.ok(!withHolesFilled(open, 4, 4).has('1:1'));
});

test('only positive-probability cells are plausible', () => {
    const keys = plausibleKeys([[0, 0.5, 0], [0.25, 0.25, 0]], 2, 3);
    assert.deepEqual([...keys].sort(), ['0:1', '1:0', '1:1']);
    assert.equal(plausibleKeys([[0, 1]], 2, 2), null);          // wrong row count
    assert.equal(plausibleKeys([[0, 1], [0]], 2, 2), null);     // wrong column count
});

test('outline follows only the outer edges of the plausible area', () => {
    assert.equal(boundarySegments(new Set(['0:0']), corners).length, 4);
    // Two side-by-side cells: the shared edge is not drawn.
    const pair = boundarySegments(new Set(['0:0', '0:1']), corners);
    assert.equal(pair.length, 6);
    assert.ok(!pair.some(s => JSON.stringify(s) === JSON.stringify([[0, 1], [1, 1]])));
    // 2x2 block has 8 outer edges.
    assert.equal(boundarySegments(new Set(['0:0', '0:1', '1:0', '1:1']), corners).length, 8);
});

test('accepting a mission sends the new probability map to the map overlay', async () => {
    let probabilities = [[0, 1]];
    const fetch = async (url, options) => {
        if (url === '/mission' && options?.method === 'POST') return reply({status: 'accepted', mission_state: 'ready'});
        if (url === '/mission') return reply({mission_state: 'ready', mission: {minutes_since_seen: 30}});
        if (url === '/probability_map') return reply({probabilities});
        return reply({}, 404);
    };
    const {app, events} = loadUI({fetch});
    app.controllerStatus = 'connected';
    await app.submitMission();
    await new Promise(r => setTimeout(r, 0));
    sent(events, {probabilities: [[0, 1]]});

    // Polling the same mission again does not refetch.
    probabilities = [[1, 0]];
    await app.fetchMissionState();
    await new Promise(r => setTimeout(r, 0));
    sent(events, {probabilities: [[0, 1]]});
});

test('a mission changed by another client replaces the stale area', async () => {
    let mission = {minutes_since_seen: 30}, probabilities = [[0, 1]];
    const fetch = async url => {
        if (url === '/mission') return reply({mission_state: 'ready', mission});
        if (url === '/probability_map') return reply({probabilities});
        return reply({}, 404);
    };
    const {app, events} = loadUI({fetch});
    await app.fetchMissionState();
    await new Promise(r => setTimeout(r, 0));
    sent(events, {probabilities: [[0, 1]]});
    mission = {minutes_since_seen: 90}; probabilities = [[1, 1]];
    await app.fetchMissionState();
    await new Promise(r => setTimeout(r, 0));
    sent(events, {probabilities: [[1, 1]]});
});

test('idle mission state clears the area', async () => {
    const fetch = async url => url === '/mission'
        ? reply({mission_state: 'idle', mission: {}}) : reply({}, 404);
    const {app, events} = loadUI({fetch});
    app.plausibleAreaKey = '{"old":true}';
    await app.fetchMissionState();
    await new Promise(r => setTimeout(r, 0));
    sent(events, {probabilities: null});
});
