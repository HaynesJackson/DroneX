const {test} = require('node:test');
const assert = require('node:assert/strict');
const {loadUI} = require('./ui-harness.cjs');

const reply = body => ({ok: true, json: async () => body});
const telemetry = (mission_state, run_id = 'run-a') => ({
    mission_state, run_id, sim_tick: 42, position: [0, 0, 0]
});

test('results are requested only at completion and a controller restart discards an in-flight report', async () => {
    let report, requests = 0, state = telemetry('found');
    const {app} = loadUI({fetch: async url => {
        if (url === '/results') {
            requests++;
            return new Promise(resolve => { report = resolve; });
        }
        if (url === '/state') return reply(state);
        return reply({mission_state: state.mission_state, run_id: state.run_id});
    }});
    await app.checkController();
    assert.equal(app.page, 'live');
    await app.openResults();
    assert.equal(requests, 0);
    state = telemetry('ended');
    await app.checkController();
    assert.equal(app.page, 'complete');
    const pending = app.openResults();
    assert.equal(app.page, 'results');
    state = telemetry('idle', null);
    await app.checkController();
    report(reply({mission_state: 'ended', run_id: 'run-a', events: []}));
    await pending;
    assert.equal(app.page, 'welcome');
    assert.equal(app.results, null);
    assert.equal(app.resultsError, '');
});

test('wrong-run reports are refused and verified partial results can be retried', async () => {
    let result = {mission_state: 'ended', run_id: 'prior-run'};
    const {app} = loadUI({fetch: async () => reply(result)});
    app.missionState = 'ended';
    app.setRun('run-a');
    await app.openResults();
    assert.match(app.resultsError, /could not be verified/);
    assert.equal(app.results, null);
    result = {
        mission_state: 'ended', run_id: 'run-a', person_found: false, end_reason: 'operator',
        path_wgs84: [[100, 200]],
        events: [{event: 'mission ended: operator', time: 22}, null, {event: 'mission started', time: 2}]
    };
    await app.openResults();
    assert.equal(app.resultsError, '');
    assert.equal(app.results.path_wgs84.length, 0);
    assert.equal(app.results.events[0].event, 'mission started');
    assert.equal(app.resultDuration, '0m 20s');
    assert.equal(app.outcomeReason, 'Operator requested return');
});

test('late configuration metadata cannot replace the operational page', async () => {
    let oldMission;
    const {app} = loadUI({fetch: async url => url === '/state' ? reply(telemetry('searching')) :
        new Promise(resolve => { oldMission = resolve; })});
    const earlier = app.fetchMissionState();
    const firstResponse = oldMission;
    await app.checkController();
    firstResponse(reply({mission_state: 'ready', run_id: 'old'}));
    oldMission(reply({mission_state: 'searching', run_id: 'run-a'}));
    await earlier;
    assert.equal(app.page, 'live');
    assert.equal(app.runKey, 'run-a');
    app.restoreStep({dronexStep: 2});
    assert.equal(app.page, 'live');
});

test('pending edits block Start and area selection waits for its Apply action', () => {
    const {app} = loadUI();
    app.controllerStatus = 'connected';
    app.missionState = 'ready';
    app.acceptedMission = {last_known_position: [0, 0]};
    assert.equal(app.canStartMission(), true);
    app.goStep(0);
    assert.equal(app.canStartMission(), false);
    app.exitSetup();
    assert.equal(app.canStartMission(), true);
    app.missionState = 'searching';
    app.guidanceMode = 'prioritize-area';
    let queued = null;
    app.queueGuidanceCommand = (...args) => { queued = args; };
    app.selectGridCell({row: 1, col: 2, center_local: [25, 15]});
    assert.equal(queued, null);
    app.sendAreaGuidance();
    assert.equal(queued[0], 'prioritize_area');
    assert.equal(queued[2].radius, 10);
});

test('recorded timeline is chronological and never invents an elapsed offset', () => {
    const {app} = loadUI();
    const rows = app.timeline([
        {time: 4382, event: 'going home: person found'},
        {time: 4324, event: 'mission started'},
        {time: null, event: 'Original time unavailable'}
    ]);
    assert.deepEqual(Array.from(rows, row => row.elapsed), ['00m 00s', '00m 58s', 'Unavailable']);
    assert.equal(rows[1].time, 4382);
    assert.equal(app.timeline([{time: 500, event: 'Search ended'}])[0].elapsed, 'Unavailable');
});

test('a pending flag cannot make detection actionable during return or after confirmation', () => {
    const {app} = loadUI();
    app.controllerStatus = 'connected';
    app.missionState = 'searching';
    app.telemetry = {detection_pending: true, current_task: 'probability_search'};
    assert.equal(app.canSendDetection(), true);
    assert.equal(app.canSendGuidance(), false);
    assert.match(app.availableActions(), /detection snapshot/);
    app.missionState = 'found';
    app.telemetry.current_task = 'return_home';
    assert.equal(app.detectionNeedsReview, false);
    assert.equal(app.canSendDetection(), false);
    assert.equal(app.canReturnHome(), false);
    assert.match(app.availableActions(), /automatically/);
});

function modifierFixture(fetch, clock = {}) {
    const {app} = loadUI({fetch, ...clock});
    app.runKey = 'run-a';
    app.controllerStatus = 'connected';
    app.missionState = 'searching';
    app.lastSimTick = 5;
    app.guidanceCommandQueue.push({type: 'exclude_cell', params: {cell: [0, 0]}});
    return app;
}
const acceptedModifier = {ok: true, status: 200, json: async () => ({status: 'accepted', command_id: 4})};
const statusReply = (last, run_id = 'run-a') => ({
    ok: true, json: async () => ({last_guidance: last, sim_tick: 6, run_id})
});

test('modifier feedback accepts only a matching processed outcome', async () => {
    for (const [status, outcome, expected] of [
        ['processed', 'plan_updated', /Processed: plan updated/],
        ['processed', 'no_change', /Processed: no change/],
        ['failed', 'failed', /^Failed/],
    ]) {
        const app = modifierFixture(async url => url === '/command' ? acceptedModifier :
            statusReply({command_id: 4, status, outcome, message: 'controller detail'}));
        await app.processGuidanceCommands();
        assert.match(app.modifierMessage, expected);
        assert.match(app.modifierMessage, /controller detail/);
        assert.equal(app.guidanceCommandBusy, false);
    }
});

test('superseded status and missing acknowledgment stop the queue without replay', async () => {
    for (const badAck of [false, true]) {
        let sends = 0;
        const app = modifierFixture(async url => {
            if (url === '/command') {
                sends++;
                return badAck ? {ok: true, status: 200, json: async () => ({status: 'accepted'})} : acceptedModifier;
            }
            return statusReply({command_id: 5, status: 'processed', outcome: 'plan_updated'});
        });
        app.guidanceCommandQueue.push({type: 'exclude_cell', params: {cell: [0, 1]}});
        await app.processGuidanceCommands();
        assert.equal(sends, 1);
        assert.match(app.modifierMessage, /outcome unknown/);
        assert.equal(app.guidanceCommandQueue.length, 0);
        assert.equal(app.guidanceCommandBusy, false);
    }
});

test('stalled telemetry times out and releases the modifier busy state', async () => {
    let reads = 0;
    const app = modifierFixture(async url => {
        if (url === '/command') return acceptedModifier;
        reads++;
        return statusReply({command_id: 4, status: 'received'});
    }, {setTimeout: (fn, delay) => delay === 250 ? (queueMicrotask(fn), 0) : setTimeout(fn, delay)});
    await app.processGuidanceCommands();
    assert.equal(reads, 24);
    assert.match(app.modifierMessage, /Timed out/);
    assert.equal(app.guidanceCommandBusy, false);
});

test('a restarted controller and an overlapping operator request cannot replay modifiers', async () => {
    let resolveStatus;
    let sent = 0;
    const app = modifierFixture(async url => {
        if (url === '/command') { sent++; return acceptedModifier; }
        return new Promise(resolve => { resolveStatus = resolve; });
    });
    app.guidanceCommandQueue.push({type: 'exclude_cell', params: {cell: [0, 1]}});
    const waiting = app.processGuidanceCommands();
    while (!resolveStatus) await new Promise(setImmediate);
    assert.equal(await app.sendOperatorCommand('return_home', {}), false);
    resolveStatus(statusReply({command_id: 4, status: 'processed', outcome: 'plan_updated'}, 'run-b'));
    await waiting;
    assert.equal(sent, 1);
    assert.match(app.guidanceMessage, /outcome is unavailable/);
    assert.equal(app.guidanceCommandQueue.length, 0);
    assert.equal(app.guidanceCommandBusy, false);
});

test('an unresponsive command request is aborted without automatically resending it', async () => {
    let requests = 0;
    const app = modifierFixture((_url, {signal}) => {
        requests++;
        return new Promise((resolve, reject) => {
            signal.addEventListener('abort', () => reject(new Error('Request timed out.')), {once: true});
        });
    }, {setTimeout: (cb, delay) => setTimeout(cb, delay === 2500 ? 1 : delay)});
    app.guidanceCommandQueue.push({type: 'exclude_cell', params: {cell: [0, 1]}});
    await app.processGuidanceCommands();
    assert.equal(requests, 1);
    assert.equal(app.guidanceCommandQueue.length, 0);
    assert.equal(app.guidanceCommandBusy, false);
    assert.match(app.modifierMessage, /outcome unknown.*timed out/i);
});

test('a newer controller failure replaces an older success in the footer', () => {
    const {app} = loadUI();
    app.feedbackCommandId = 4;
    app.modifierMessage = 'Processed: plan updated. Priority applied.';
    app.lastGuidance = {command_id: 5, status: 'failed', outcome: 'failed', message: 'Cell unavailable'};
    assert.match(app.commandFeedback.text, /Cell unavailable/);
    assert.equal(app.commandFeedback.error, true);
});

test('FINAL-HOME sends only one reload after reviewing the saved run and waits for fresh Idle', async () => {
    const local = new Map();
    const storage = {getItem: k => local.get(k), setItem: (k,v) => local.set(k,v), removeItem: k => local.delete(k)};
    const sent = [];
    const {app} = loadUI({sessionStorage:storage, fetch:async (url, options) => {
        sent.push([url, JSON.parse(options.body)]);
        return reply({status:'accepted'});
    }});
    app.setRun('run-a');
    app.missionState = 'ended';
    app.telemetry = {run_id: 'run-a', archive_status: 'failed', controller_instance_id: 'old-instance'};
    app.results = {archive_status: 'pending', run_id:'run-a'};
    assert.equal(app.archiveState, 'failed');
    app.returnHome();
    assert.equal(app.page, 'complete');
    assert.equal(local.has('dronex.completed.home'), false);
    app.telemetry.archive_status = 'saved';
    app.returnHome();
    app.returnHome();
    assert.deepEqual(sent, [['/mission/reload', {run_id:'run-a', controller_instance_id:'old-instance'}]]);
    assert.equal(app.page,'reloading');
    assert.equal(app.missionState,'ended');
    assert.equal(app.canConfigureMission(),false);
    assert.equal(app.reloadPreparedFor, 'old-instance');
    app.controllerStatus = 'connected';
    app.acknowledgeFreshIdle({mission_state: 'idle', controller_instance_id: 'old-instance'}, true);
    assert.equal(app.reloadPreparedFor, 'old-instance');
    app.acknowledgeFreshIdle({mission_state: 'idle', controller_instance_id: 'new-instance'}, false);
    assert.equal(app.reloadPreparedFor, 'old-instance');
    app.acknowledgeFreshIdle({mission_state: 'idle', controller_instance_id: 'new-instance'}, true);
    assert.equal(app.reloadPreparedFor, null);
    const restored = loadUI({sessionStorage:storage}).app;
    restored.setRun('run-a');
    restored.missionState = 'ended';
    assert.equal(restored.page,'welcome');
    restored.setRun('run-b');
    assert.equal(restored.page,'complete');
});

test('FINAL-BATCH exact grid identities and reverse rectangle boundaries', () => {
    const {cellLabel,inRectangle} = require('../system/controllers/mavic2pro_patrol/static/grid-overlay.js');
    assert.equal(cellLabel(22,17),'R23');
    assert.equal(cellLabel(0,26),'AA1');
    const a={x:3,y:2}, b={x:9,y:15};
    assert.equal(inRectangle({x:3,y:15},a,b),true);
    assert.equal(inRectangle({x:3,y:15},b,a),true);
    assert.equal(inRectangle({x:2.99,y:15},b,a),false);
});

test('reload preparation expires without replaying the request or unlocking the old controller', async () => {
    const sent = [];
    const {app} = loadUI({fetch:async (url, options) => {
        sent.push([url,JSON.parse(options.body)]);
        return reply({status:'accepted'});
    }});
    app.setRun('run-one');
    app.missionState = 'ended';
    app.telemetry = {run_id:'run-one',controller_instance_id:'controller-one',archive_status:'saved'};
    app.results = {run_id:'run-one',archive_status:'saved'};
    app.returnHome();
    assert.equal(app.page,'reloading');
    app.watchReload(Date.now()-1);
    assert.equal(app.page,'welcome');
    assert.match(app.reloadNotice,/fresh controller/i);
    app.returnHome();
    assert.equal(sent.length,1);
    app.missionState = 'idle';
    app.controllerStatus = 'connected';
    app.acknowledgeFreshIdle({mission_state:'idle',controller_instance_id:'controller-one'},true);
    assert.equal(app.canConfigureMission(), false);
});

test('failed archive verification returns to report recovery without displaying manual reload instructions', async () => {
    const {app} = loadUI({fetch:async url => url === '/mission/reload' ? {ok:false,json:async()=>({
        error:'Retry saving before reloading.',archive_status:'failed'
    })} : reply({run_id:'run-one',mission_state:'ended',archive_status:'failed'})});
    app.setRun('run-one');
    app.missionState = 'ended';
    app.homeRun = 'run-one';
    app.reloadPreparedFor = 'controller-one';
    app.reloadDeadline = Date.now()+45000;
    app.telemetry = {run_id:'run-one',controller_instance_id:'controller-one',archive_status:'saved'};
    await app.requestNativeReload('run-one','controller-one');
    assert.equal(app.page,'results');
    assert.equal(app.archiveState,'failed');
    assert.equal(app.canReturnFromReport,false);
    assert.equal(app.homeRun,null);
});

test('FINAL-BATCH reports a confirmed cell, an unknown cell and remaining unsent cells', async () => {
    let sent = [];
    const {app} = loadUI({fetch: async (url, options) => {
        if (url === '/command') {
            sent.push(JSON.parse(options.body));
            return {ok:true,status:200,json:async()=>({status:'accepted',command_id:sent.length})};
        }
        const command_id = sent.length === 1 ? 1 : 8;
        return {ok:true,json:async()=>({run_id:'run-a',sim_tick:10,last_guidance:{
            command_id,status:'processed',outcome:'plan_updated',message:'Cell excluded'
        }})};
    }});
    app.runKey = 'run-a';
    app.controllerStatus = 'connected';
    app.missionState = 'searching';
    assert.equal(app.batchStatus([0,0]), 'Search area unavailable');
    app.searchableCellKeys = new Set(['0,0','0,1','0,2']);
    app.batchRows = [0,1,2].map(col=>({cell:[0,col],status:'Not sent'}));
    for (let i=0;i<3;i++) app.guidanceCommandQueue.push({type:'exclude_cell',params:{cell:[0,i]},batchIndex:i});
    await app.processGuidanceCommands();
    assert.deepEqual(sent.map(entry=>entry.params.cell),[[0,0],[0,1]]);
    assert.ok(sent.every(entry => entry.run_id === 'run-a' && entry.selection_batch && !('batchIndex' in entry)));
    assert.deepEqual(app.batchRows.map(row=>row.status),['Applied','Unknown','Not sent']);
});
