const {test} = require('node:test');
const assert = require('node:assert/strict');
const {loadUI} = require('./ui-harness.cjs');
const {StartClient} = require('../system/controllers/mavic2pro_patrol/static/pbi67-start.js');
const reply = (data, status = 200) => ({ok: status < 400, status, json: async () => data});

test('configure and Start use existing API without a manual zone', async () => {
    const calls = [];
    const fetch = async (url, options) => {
        calls.push([url, options?.method || 'GET']);
        if (url === '/mission/start') return reply({status: 'accepted', start_pending: true}, 202);
        return reply(options?.method === 'POST' ? {status: 'accepted', mission_state: 'ready'} :
            {mission_state: 'ready', mission: {last_known_position: [0, 0]}});
    };
    const start = new StartClient(fetch);
    const {app, html} = loadUI({fetch, DroneXStart: {start: app => start.start(app)}});
    app.controllerStatus = 'connected'; app.$store = {pbi67Start: start};
    await app.submitMission();
    assert.equal(app.missionState, 'ready'); assert.equal(app.canStartMission(), true);
    await app.startSearch();
    assert.equal(start.pending, true); assert.equal(app.canStartMission(), false);
    assert.equal(calls.filter(([url]) => url === '/mission/start').length, 1);
    assert.equal(html.includes('Add Area'), false); assert.equal(html.includes('Load Zones'), false);
    assert.equal(html.includes('missionId'), false); assert.equal(html.includes('Add Zone'), false);
});

test('unavailable actions cannot send requests even through their handlers', async () => {
    let calls = 0;
    const {app} = loadUI({fetch: async () => {calls++; throw Error('must not send');}, DroneXStart: {start() {calls++;}}});
    for (const missionState of ['idle', 'ready', 'searching', 'investigating', 'confirming', 'found']) {
        app.missionState = missionState;
        app.controllerStatus = 'stale';
        await app.startSearch(); await app.investigateArea();
        await app.sendOperatorCommand('confirm_detection', {});
        await app.submitMission();
    }
    app.controllerStatus = 'connected';
    for (const missionState of ['idle', 'ready', 'investigating', 'confirming', 'found']) {
        app.missionState = missionState; assert.equal(app.canSendGuidance(), false);
        await app.investigateArea();
    }
    assert.equal(calls, 0);
});

test('investigate uses #68 contract and distinguishes pending, received and processed', async () => {
    let resolve, sent;
    const {app} = loadUI({fetch: (url, options) => {
        assert.equal(url, '/command'); sent = JSON.parse(options.body);
        return new Promise(done => resolve = done);
    }});
    app.controllerStatus = 'connected'; app.missionState = 'searching';
    app.investigate = {x: '-45', y: '15', radius: '10', timebox: '60'};
    const pending = app.investigateArea();
    assert.equal(app.guidanceMessage, 'Sending command...'); assert.equal(app.canSendGuidance(), false);
    assert.equal(await app.investigateArea(), false);
    resolve(reply({status: 'accepted', command_id: 7}));
    assert.equal(await pending, true);
    assert.deepEqual(sent, {type: 'investigate', params: {location: [-45, 15], radius: 10, timebox: 60}});
    assert.match(app.guidanceMessage, /Received #7/); assert.equal(app.canSendGuidance(), false);
    app.lastGuidance = {command_id: 7, type: 'investigate', status: 'processed', outcome: 'plan_updated', message: 'Investigating location. Search paused.'};
    app.observeGuidance(app.lastGuidance);
    assert.match(app.guidanceMessage, /Processed: plan updated/); assert.equal(app.canSendGuidance(), true);
    assert.equal(app.missionState, 'searching');
});

test('invalid guidance and backend rejection explain what must be corrected', async () => {
    let calls = 0;
    const {app} = loadUI({fetch: async () => {calls++; return reply({status: 'rejected', error: 'Navigation requires a started mission.'}, 409);}});
    app.controllerStatus = 'connected'; app.missionState = 'searching';
    app.investigate = {x: '', y: '0', radius: '10', timebox: '60'};
    await app.investigateArea(); assert.equal(calls, 0); assert.ok(app.guidanceMessage.includes('numeric X/Y'));
    app.investigate.x = '0'; app.investigate.radius = '0';
    await app.investigateArea(); assert.equal(calls, 0);
    app.investigate.radius = '10'; await app.investigateArea();
    assert.equal(calls, 1); assert.match(app.guidanceMessage, /Rejected: Navigation requires/);
    assert.equal(app.guidancePendingId, null); assert.equal(app.canSendGuidance(), true);
});

test('network ambiguity blocks automatic replay and controller failures remain failures', async () => {
    let calls = 0;
    const {app} = loadUI({fetch: async () => {calls++; throw Error('lost');}});
    app.controllerStatus = 'connected'; app.missionState = 'searching';
    app.investigate = {x: '0', y: '0', radius: '10', timebox: '60'};
    await app.investigateArea(); assert.equal(app.guidanceOutcomeUnknown, true);
    await app.investigateArea(); assert.equal(calls, 1);
    app.guidanceOutcomeUnknown = false; app.guidancePendingId = 10;
    app.observeGuidance({command_id: 10, status: 'failed', outcome: 'failed', message: 'Handler failed'});
    assert.equal(app.guidanceError, true); assert.match(app.guidanceMessage, /Failed/);
});

test('detection confirmation shares command feedback and requires a pending detection', async () => {
    let payload;
    const {app} = loadUI({fetch: async (url, options) => {
        payload = JSON.parse(options.body); return reply({status: 'accepted', command_id: 9});
    }});
    app.controllerStatus = 'connected'; app.missionState = 'confirming';
    app.telemetry = {detection_pending: false};
    assert.equal(await app.sendOperatorCommand('confirm_detection', {}), false);
    app.telemetry.detection_pending = true;
    assert.equal(await app.sendOperatorCommand('confirm_detection', {}), true);
    assert.deepEqual(payload, {type: 'confirm_detection', params: {}});
    assert.match(app.guidanceMessage, /Received #9/);
});

test('terrain and field errors remain visible and numeric text is not silently truncated', async () => {
    const {app, html} = loadUI({fetch: async () => reply({errors: [{field: 'terrain', message: 'Reload Webots and try again.'}]}, 503)});
    app.controllerStatus = 'connected';
    app.form.minutes_since_seen = '2abc'; assert.equal(app.buildPayload().minutes_since_seen, '2abc');
    await app.submitMission();
    assert.equal(app.errors.terrain, 'Reload Webots and try again.');
    assert.ok(html.includes('Object.entries(errors)')); assert.ok(html.includes('role="alert"'));
    assert.match(app.guidanceOutcomeLabel({status: 'processed', outcome: 'no_change'}), /Processed: no change/);
});

test('controller restart clears pending command without inventing a processed outcome', async () => {
    const {app} = loadUI({fetch: async url => reply(url === '/coverage' ? {coverage_percent: 0} :
        {sim_tick: 1, position: [0,0,0], position_valid: false, mission_state: 'idle', last_guidance: null})});
    app.lastSimTick = 100; app.lastSimTickAt = 0; app.guidancePendingId = 7;
    await app.checkController();
    assert.equal(app.guidancePendingId, null);
    assert.match(app.guidanceMessage, /Previous command outcome is unavailable/);
    assert.equal(app.lastGuidance, null);
});

test('realistic pending detection accepts decisions in every active backend state', async () => {
    for (const missionState of ['searching', 'investigating', 'confirming']) {
        for (const type of ['confirm_detection', 'reject_detection']) {
            let sent = 0;
            const {app} = loadUI({fetch: async () => {sent++; return reply({status:'accepted', command_id:11});}});
            app.controllerStatus='connected'; app.missionState=missionState; app.telemetry={detection_pending:true};
            assert.equal(app.canSendDetection(), true);
            assert.equal(await app.sendOperatorCommand(type, {}), true);
            assert.equal(sent, 1);
            app.lastGuidance={command_id:11,status:'processed',outcome:'plan_updated',message:'Decision processed'};
            app.observeGuidance(app.lastGuidance);app.telemetry.detection_pending=false;
            assert.equal(app.canSendDetection(), false);
        }
    }
});
test('active investigation never admits a second interrupt and found is not completion', async () => {
    let sent=0;
    const {app}=loadUI({fetch:async()=>{sent++;return reply({status:'accepted',command_id:12});}});
    app.controllerStatus='connected';app.missionState='investigating';
    app.investigate={x:'1',y:'2',radius:'10',timebox:'60'};
    assert.equal(await app.investigateArea(),false);assert.equal(sent,0);
    app.missionState='found';assert.equal(app.availableActions(),'Person confirmed. Awaiting mission completion.');
});
