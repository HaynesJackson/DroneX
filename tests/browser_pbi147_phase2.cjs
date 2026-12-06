
const { chromium } = require(process.env.DRONEX_PLAYWRIGHT_PACKAGE || 'playwright');
const { readFileSync, mkdirSync } = require('node:fs');
const { resolve } = require('node:path');
const assert = require('node:assert/strict');

const [assetPath, chromiumPath, baselineFlag] = process.argv.slice(2);
const phase1 = baselineFlag === '--phase1';
const root = resolve(process.env.DRONEX_SOURCE_ROOT || resolve(__dirname, '..'), 'system/controllers/mavic2pro_patrol');
const origin = 'http://dronex.test';
const template = readFileSync(resolve(root, 'templates/index.html'), 'utf8')
    .replace(/\{\{\s*url_for\('static', filename='([^']+)'\)\s*\}\}/g, '/static/$1');
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aT0YAAAAASUVORK5CYII=', 'base64');
const point = (x, y) => [37.835788 + y * .000009, -119.4911545 + x * .000011];
const terrain = [point(-60,-60), point(60,-60), point(60,60), point(-60,60)];
const defaults = {
    last_known_position: [0, 0], minutes_since_seen: 0,
    person: {age_group: 'unknown', mobility: 'unknown', physical_condition: 'unknown',
        mobility_limitations: 'unknown', familiar_with_area: 'unknown', possible_destinations: [], notes: ''},
    weather: {since_disappearance: 'clear', current: 'clear'},
    drone: {start_position: [0, 0], max_flight_minutes: 30, detection_range: 20, speed_mps: .5, camera_fov_degrees: 45}
};
const grid = {num_rows: 1, num_cols: 2, cell_size: 10, cells: [0,1].map(col => ({
    row: 0, col, center_local: [5 + 10 * col, 5],
    corners_wgs84: [point(col * 10, 0), point(col * 10 + 10, 0), point(col * 10 + 10, 10), point(col * 10, 10)]
}))};
let mission = defaults;
let state = 'idle';
let run = null;
let task = 'probability_search';
let pending = false;
let cameraFps = 5;
let enabled = true;
let exclusions = [[0,0]];
let id = 0;
let tick = 0;
let paused = false;
let reason = null;
let last = null;
let commandId = 0;
let rejectConfirm = false;
let instance = 'first-instance';
let archiveStatus = null;
let retryFails = true;
let liveGridUnavailable = false;
let investigationCenter = [4,6];
const namedRun = 'a'.repeat(32);
const otherRun = 'b'.repeat(32);
const history = [];
const posts = [];
const errors = [];

const locations = {last_known: point(-45,15), configured_launch: point(0,0), takeoff: point(2,2)};
const events = [{event:'mission ended: person found',time:300}, {event:'mission started',time:240},
    {event:'going home: person found',time:280}];

function api(url, request) {
    if (request.method() === 'POST') {
        const payload = request.postDataJSON();
        posts.push([url, payload]);
        if (url === '/mission') {
            if (!phase1) assert.equal(request.headers()['x-dronex-mission-name'], 'Trail%20search');
            mission = {...defaults, ...payload, drone: {...defaults.drone, ...payload.drone},
                person: {...defaults.person, ...payload.person}, weather: {...defaults.weather, ...payload.weather}};
            state = 'ready'; run = namedRun;
            return {mission_state:state, mission, run_id:run, status:'accepted'};
        }
        if (url === '/mission-history/' + run + '/retry') {
            if (retryFails) return {error:'Fixture storage denied. Try again.'};
            archiveStatus = 'saved';
            return {run_id:run, archive_status:archiveStatus};
        }
        if (url === '/mission/start') {
            state = 'searching';
            return {status:'accepted', start_pending:true};
        }
        if (url === '/camera/settings') {
            if ('fps' in payload) cameraFps = payload.fps;
            if ('enabled' in payload) enabled = payload.enabled;
            return {status:'accepted', fps:cameraFps, enabled};
        }
        if (url === '/command') {
            if (payload.selection_batch && payload.type === 'exclude_cell') exclusions.push(payload.params.cell);
            const kind = payload.type;
            const failed = kind === 'confirm_detection' && rejectConfirm;
            if (kind === 'investigate') { state = 'investigating'; task = 'investigate'; }
            if (kind === 'reject_detection') pending = false;
            if (kind === 'confirm_detection' && !failed) { state = 'found'; task = 'return_home'; }
            // Exercise a stale pending bit paired with authoritative Found.
            if (phase1 && kind === 'confirm_detection' && !failed) pending = false;
            last = {command_id: ++commandId, type:kind, status:failed ? 'failed' : 'processed',
                outcome:failed ? 'failed' : 'plan_updated', message:failed ? 'Fixture refused confirmation' : 'Controller applied command'};
            return {status:'accepted', command_id:commandId};
        }
        return {status:'accepted'};
    }
    if (url === '/state') {
        if (!paused) tick++;
        return {sim_tick:tick, position_wgs84:point(Math.min(40,tick), 0), position:[5, 0, 10], position_valid:true,
            mission_state:state, run_id:run, controller_instance_id:instance, current_task:task, destination:[20,10], battery_percent:78,
            archive_status:archiveStatus,
            prioritized_cells:[[0,1]], excluded_cells:exclusions,
            current_task_progress: task === 'investigate' ? {center:investigationCenter,radius:10,timebox:60,time_left:42} : {},
            investigation: task === 'investigate' ? {center_local:investigationCenter,center_wgs84:point(...investigationCenter),radius:10} : null,
            completion:state === 'ended' ? {coverage_percent:2.3,completed_cells:[[0,0]]} : null,
            detection_pending:pending, detection_id:id, detection_confidence:.84, detection_location:[3,8,11],
            last_guidance:last, end_reason:reason, mission_locations:locations, mission_elapsed_seconds:60,
            mission_locations_local:{last_known:[-45,15], configured_launch:[0,0], takeoff:[2,2]},
            mission_events:events.slice(1), completed_cells:state === 'ended' ? [[0,0]] : []};
    }
    if (url === '/mission') return {defaults, mission, mission_state:state, run_id:run};
    if (url === '/coverage') return {coverage_percent:2.3};
    if (url === '/camera/settings') return {fps:cameraFps, enabled};
    if (url === '/probability_map') return {probabilities:[[.1,.9]]};
    if (url === '/grid_cells') return grid;
    if (url === '/cell_waypoints') return {search_cells:grid.cells};
    if (url === '/map_geometry') return {terrain_outline:terrain};
    if (url === '/mission-history') return {reports:history, more:false, skipped:0};
    if (url.startsWith('/mission-history/')) return history.find(report => report.run_id === url.split('/').at(-1)) || null;
    if (url === '/results') return {mission_state:'ended', run_id:run, end_reason:reason, person_found:reason === 'person found',
        archive_status:archiveStatus,
        coverage_percent:2.3, completed_cells:[[0,0]], configuration:mission, probabilities:[[.1,.9]],
        mission_locations:locations, confirmed_detection:reason === 'person found' ? {
            id:2, confidence:.84, location:[3,8,11], captured_at:251, confirmed_at:279
        } : null, path_wgs84:[point(0,0),point(20,5)],
        events:events.map(entry => ({...entry,event:entry.event.replace('person found',reason)}))};
    return null;
}

function fixtureArchive(runId, found) {
    const offset = found ? -18 : 30;
    const archivedGrid = {...grid, cells:grid.cells.map(cell => ({...cell,
        center_local: [cell.center_local[0] + offset, cell.center_local[1] + 15],
        corners_wgs84: [point(cell.col * 10 + offset, 15), point(cell.col * 10 + offset + 10, 15),
            point(cell.col * 10 + offset + 10, 25), point(cell.col * 10 + offset, 25)]}))};
    return {
        run_id:runId, mission_state:'ended', display_name:found ? 'Trail search' : 'Search mission ' + runId.slice(0,8),
        started_at:found ? '2026-12-04T13:01:00Z' : '2026-12-04T15:03:00Z',
        completed_at:found ? '2026-12-04T13:03:09Z' : '2026-12-04T15:03:40Z',
        duration_seconds:found ? 129 : 40, end_reason:found ? 'person found' : 'operator',
        person_found:found, coverage_percent:found ? 7.2 : 1.8, completed_cells:found ? [[0,1]] : [],
        configuration:{...defaults, person:{...defaults.person, notes:found ? 'Archived ridge notes' : 'Archived valley notes'}},
        events:[{time:90, event:'mission started'}, {time:found ? 112 : 100, event:found ? 'Person confirmed' : 'going home: operator'}],
        path_wgs84:[point(offset,15), point(offset + 17,22)], grid:archivedGrid, probabilities:found ? [[.35,.65]] : [[.8,.2]],
        terrain_outline:[point(offset - 10,5), point(offset + 30,5), point(offset + 30,35), point(offset - 10,35)],
        mission_locations:{last_known:point(offset,15), configured_launch:point(offset + 2,15),
            ...(found && {detection:point(offset + 10,20)})},
        mission_locations_local:{last_known:[offset,15], configured_launch:[offset + 2,15],
            ...(found && {detection:[offset + 10,20,8]})},
        evidence_available:found,
        confirmed_detection:found ? {id:2, confidence:.84, location:[offset + 10,20,8], captured_at:96, confirmed_at:112} : null
    };
}

async function routeRequest(route) {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) {
        const files = {'cdn.min.js':'alpine.js', 'browser@4':'tailwind.js', 'leaflet.js':'leaflet.js', 'leaflet.css':'leaflet.css'};
        const asset = files[url.pathname.split('/').pop()];
        if (asset) {
            return route.fulfill({path:resolve(assetPath,asset),
                contentType:asset.endsWith('.css') ? 'text/css' : 'application/javascript'});
        }
        if (request.resourceType() === 'image') return route.fulfill({body:png, contentType:'image/png'});
        return route.abort();
    }
    if (url.pathname === '/') return route.fulfill({body:template, contentType:'text/html; charset=utf-8'});
    if (url.pathname.startsWith('/static/')) return route.fulfill({path:resolve(root,'.' + url.pathname)});
    if (['/detection/snapshot','/camera/stream','/mission-history/' + namedRun + '/snapshot'].includes(url.pathname)) {
        return route.fulfill({body:png, contentType:'image/png'});
    }
    if (url.pathname === '/mission-history/' + run + '/retry' && retryFails) {
        posts.push([url.pathname, null]);
        return route.fulfill({status:503, json:{error:'Fixture storage denied. Try again.'}});
    }
    if (url.pathname === '/grid_cells' && liveGridUnavailable) {
        return route.fulfill({status:503, json:{error:'Fixture live grid unavailable'}});
    }
    if (url.pathname === '/mission/reload' && request.method() === 'POST') {
        posts.push([url.pathname, request.postDataJSON()]);
        return route.fulfill({status:409,json:{error:'Fixture reload was rejected. The report is still saved.'}});
    }
    const data = api(url.pathname, request);
    return route.fulfill({status:data ? 200 : 404, json:data || {}});
}

async function main() {
    const browser = await chromium.launch({executablePath:resolve(chromiumPath), timeout:10000});
    let page;
    try {
        const context = await browser.newContext({viewport:{width:1280,height:800}});
        context.setDefaultTimeout(6500);
        await context.route('**/*',routeRequest);
        await context.addInitScript(() => {
            let leaflet;
            Object.defineProperty(window, 'L', {configurable:true, get:() => leaflet, set(value) {
                leaflet = value;
                value?.Map?.addInitHook(function () { window.fixtureMap = this; });
            }});
        });
        page = await context.newPage();
        page.on('pageerror', error => errors.push(error.message));
        const click = name => page.getByRole('button',{name,exact:true}).click();
        const heading = name => page.getByRole('heading',{name,exact:true}).first().waitFor();
        const capture = async (name, options = {}) => {
            if (!process.env.DRONEX_SCREENSHOTS || phase1) return;
            mkdirSync(process.env.DRONEX_SCREENSHOTS,{recursive:true});
            await page.screenshot({path:resolve(process.env.DRONEX_SCREENSHOTS, name + '.png'), ...options});
        };
        const field = model => page.locator('[x-model="' + model + '"]');
        const next = label => click(phase1 ? 'Next' : label);
        await page.goto(origin, {waitUntil:'domcontentloaded'});
        await page.locator('.dx-connection').getByText('Connected',{exact:true}).waitFor();
        if (!phase1) await page.getByText('Completed missions will appear here.').waitFor();
        await capture('01-welcome');
        if (!phase1) {
            await page.keyboard.press('Tab');
            assert.equal(await page.evaluate(() => document.activeElement.id), 'missionName');
            assert.ok(await page.evaluate(() => {
                const style = getComputedStyle(document.activeElement);
                return style.outlineStyle === 'solid' && parseFloat(style.outlineWidth) >= 2;
            }));
        }
        await page.locator('#missionName').fill('Trail search');
        await click('Create New Mission');
        if (!phase1) {
            await heading('Location information');
            await capture('02-location');
            const logo = page.locator('.fs-wordmark img');
            await logo.evaluate(img => img.decode());
            assert.equal(await page.locator('.fs-progress-drone i').first().evaluate(e => getComputedStyle(e).animationName),'fs-rotor');
            await page.emulateMedia({reducedMotion:'reduce'});
            assert.equal(await page.locator('.fs-progress-drone i').first().evaluate(e => getComputedStyle(e).animationName),'none');
            await page.emulateMedia({reducedMotion:'no-preference'});
        }
        await field('form.last_known_position_x').fill('-45');
        await next('Next: Person Details');
        await page.getByText('Enter a number for both coordinates',{exact:false}).waitFor();
        await field('form.last_known_position_y').fill('15');
        await capture('02b-location-populated');
        await next('Next: Person Details');
        if (!phase1) {
            await click('Add destination');
            await page.locator('[x-model="dest.x"]').fill('-30');
            await page.locator('[x-model="dest.y"]').fill('30');
            await field('form.person.age_group').selectOption('unknown');
        }
        await capture('03-person-details');
        if (!phase1) {
            await field('form.person.notes').fill('Long description '.repeat(30));
            assert.ok(await page.locator('.fs-setup-scroll').evaluate(e => e.scrollWidth <= e.clientWidth));
        }
        await field('form.person.notes').fill('Blue coat and backpack');
        await next('Next: Environment');
        if (!phase1) {
            assert.equal(await field('form.weather.current').locator('option[value=""]').isDisabled(),true);
            await field('form.weather.current').selectOption('__default__');
        }
        await capture('04-environment');
        await field('form.weather.current').selectOption('fog');
        await next('Next: Drone Settings');
        await capture('05-drone-configuration');
        await field('form.drone.speed_mps').fill('2');
        await next('Review Mission');
        if (phase1) {
            await page.getByText('Reusable Scenarios',{exact:true}).first().click();
        } else {
            await page.getByRole('button',{name:'Edit Person',exact:true}).click();
            await heading('Missing person details');
            assert.equal(await field('form.person.notes').inputValue(),'Blue coat and backpack');
            await click('Return to Review');
            await capture('06-review');
            await page.setViewportSize({width:390,height:800});
            assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
            await page.setViewportSize({width:1280,height:800});
        }
        await page.locator('#scenarioName').fill('May Lake');
        await click('Save Scenario');
        assert.equal(posts.filter(([url]) => url !== '/camera/settings').length,0);
        await page.reload({waitUntil:'domcontentloaded'});
        await page.locator('.dx-connection').getByText('Connected',{exact:true}).waitFor();
        await page.locator('#missionName').fill('Trail search');
        await page.locator('#welcomeScenario').selectOption('May Lake');
        await click('Load Scenario and Continue');
        await next('Next: Person Details');
        assert.equal(await field('form.person.notes').inputValue(),'Blue coat and backpack');
        await next('Next: Environment');
        assert.equal(await field('form.weather.current').inputValue(),'fog');
        await next('Next: Drone Settings');
        assert.equal(await field('form.drone.speed_mps').inputValue(),'2');
        await next('Review Mission');
        if (!phase1) {
            await page.getByText('Loaded from saved scenario: May Lake',{exact:true}).waitFor();
            await capture('06b-review-scenario');
        }
        await click('Confirm Configuration');
        await page.getByTestId('pbi67-start').waitFor();
        assert.equal(posts.filter(([url]) => url === '/mission/start').length,0);
        await capture('07-ready-to-launch');
        await click('Edit Configuration');
        await field('form.last_known_position_x').fill('-40');
        await page.getByTestId('pbi67-start').waitFor({state:'hidden'});
        await click('Discard edits');
        await page.getByTestId('pbi67-start').click();
        await heading('Live mission');
        if (!phase1) {
            await page.getByRole('meter',{name:'Battery remaining'}).waitFor();
            await page.getByRole('meter',{name:'Visited coverage percentage'}).waitFor();
            const count = posts.length;
            await page.locator('path[fill="#AF713D"]').first().click();
            await page.locator('.leaflet-popup-content').getByText(/Last known position.*Local -45.0, 15.0 m/).waitFor();
            await page.locator('.leaflet-popup-close-button').click();
            assert.equal(posts.length,count);
            await page.getByText('Manage active guidance',{exact:true}).click();
            for (const name of ['Remove','Restore']) {
                const button = page.getByRole('button',{name,exact:true});
                assert.ok(await button.evaluate(e => {
                    const rgb = value => value.match(/\d+/g).slice(0,3).map(n => Number(n) / 255);
                    const light = color => rgb(color).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
                        .reduce((acc,v,i) => acc + v * [.2126,.7152,.0722][i],0);
                    const style = getComputedStyle(e);
                    const lums = [light(style.color),light(style.backgroundColor)].sort((a,b) => a-b);
                    return (lums[1] + .05) / (lums[0] + .05) >= 4.5;
                }));
            }
            await page.getByText('Manage active guidance',{exact:true}).click();
        }
        if (!phase1) await page.locator('.dx-right').evaluate(e => e.scrollTop = 0);
        await capture('08-live-search');
        if (!phase1) {
            assert.ok(posts.some(([url,payload]) => url === '/camera/settings' && payload.fps === 30));
            await page.getByText('Camera settings',{exact:true}).click();
            await page.locator('#cameraFps').focus();
            await page.keyboard.press('ArrowLeft');
            await page.waitForFunction(() => localStorage.getItem('dronex.camera.fps') === '29');
            await capture('08b-camera-preference');
            await page.getByText('Camera settings',{exact:true}).click();
            const footer = page.locator('.fs-operation-footer');
            const height = (await footer.boundingBox()).height;
            await click('Event log');
            await page.getByRole('region',{name:'Mission event log'}).waitFor();
            assert.ok(Math.abs((await footer.boundingBox()).height - height) < 2);
            await capture('08c-event-log');
            await page.keyboard.press('Escape');
            assert.equal(await page.getByRole('button',{name:'Event log',exact:true}).getAttribute('aria-expanded'),'false');

            const count = posts.filter(([url]) => url === '/command').length;
            await click('Select area');
            await page.getByLabel('Cell ID',{exact:true}).fill('B1');
            await click('Toggle cell');
            await page.getByText('1 selected · 1 eligible · 0 ineligible',{exact:true}).waitFor();
            await click('Clear selection');
            const [from,to] = await page.evaluate(centers => {
                const map = window.fixtureMap;
                map.setView([(centers[0][0] + centers[1][0])/2, (centers[0][1] + centers[1][1])/2], 19, {animate:false});
                const box = map.getContainer().getBoundingClientRect();
                const positions = centers.map(center => map.latLngToContainerPoint(center));
                return [[box.x + Math.min(...positions.map(p=>p.x))-10,box.y + Math.min(...positions.map(p=>p.y))-10],
                    [box.x + Math.max(...positions.map(p=>p.x))+10,box.y + Math.max(...positions.map(p=>p.y))+10]];
            }, [point(5,5),point(15,5)]);
            for (const [a,b] of [[from,to],[to,from]]) {
                await page.mouse.move(...a);
                await page.mouse.down();
                await page.mouse.move(...b,{steps:10});
                await page.mouse.up();
                await page.getByText('2 selected · 1 eligible · 1 ineligible',{exact:true}).waitFor();
                assert.equal(posts.filter(([url]) => url === '/command').length,count);
            }
            await capture('08d-rectangle-preview');
            await click('Exclude selected · 1');
            await page.waitForFunction(() => document.querySelector('.fs-batch-outcomes summary')?.textContent.includes('1 applied'));
            assert.deepEqual(posts.filter(([,payload]) => payload.selection_batch).map(([,payload]) => payload.params.cell),[[0,1]]);
            await page.getByText('Manage active guidance',{exact:true}).click();
            assert.equal(await page.locator('.fs-batch-outcomes').getAttribute('open'), '');
            await capture('08e-rectangle-processed');
            await page.getByText('Manage active guidance',{exact:true}).click();
        }
        await click(phase1 ? 'Open investigation controls' : 'Enter investigation location');
        await page.locator('#investigateX').fill(phase1 ? '-45' : '4');
        await page.locator('#investigateY').fill(phase1 ? '15' : '6');
        await click('Send Investigate');
        await page.waitForFunction(() => document.querySelector('.dx-send-investigate')?.disabled === true);
        if (!phase1) {
            await page.locator('.fs-operation-footer').getByText('An investigation is in progress.',{exact:true}).waitFor();
            await page.locator('.dronex-investigation-radius').waitFor();
            const blueMarkers = page.locator('path[fill="#285D73"]');
            const launch = await blueMarkers.nth(0).boundingBox();
            const takeoff = await blueMarkers.nth(1).boundingBox();
            const commandCount = posts.filter(([url]) => url === '/command').length;
            await page.mouse.click(launch.x + launch.width / 2 + 7.5 * (takeoff.x - launch.x),
                launch.y + launch.height / 2 + 2.5 * (takeoff.y - launch.y));
            await page.getByText('Cell B1',{exact:true}).filter({visible:true}).first().waitFor();
            await page.getByText('Cell A1',{exact:true}).filter({visible:true}).first().waitFor();
            assert.equal(posts.filter(([url]) => url === '/command').length,commandCount);
            await capture('09-live-investigation');
            investigationCenter = [32,18];
            await page.waitForFunction(() => {
                const app = Alpine.$data(document.querySelector('.fieldstone'));
                return app.telemetry.investigation?.center_local[0] === 32 && app.activeCell === null;
            });
            await page.locator('.dronex-investigation-radius').waitFor();
            await capture('09b-outside-grid-investigation');
        }
        state = 'searching';
        task = 'probability_search';
        pending = true;
        id = 1;
        const confirmName = phase1 ? 'Confirm' : 'Confirm Person';
        const rejectName = phase1 ? 'Reject' : 'Reject Detection';
        if (!phase1) {
            await page.locator('.dronex-investigation-radius').waitFor({state:'detached'});
            await page.getByRole('button',{name:'Confirm Person',exact:true}).waitFor();
            await page.waitForFunction(() => {
                const sidebar = document.querySelector('.dx-right').getBoundingClientRect();
                const card = document.querySelector('.fs-detection-card').getBoundingClientRect();
                return card.top >= sidebar.top && card.bottom <= sidebar.bottom;
            });
            await capture('10-pending-detection');
            await click('Enlarge detection snapshot');
            await page.getByRole('dialog').waitFor();
            await page.keyboard.press('Escape');
            rejectConfirm = true;
            await click(confirmName);
            await page.locator('.fs-operation-footer').getByText('Fixture refused confirmation',{exact:false}).first().waitFor();
            assert.ok(await page.getByRole('button',{name:confirmName,exact:true}).isVisible());
            rejectConfirm = false;
        }
        await click(rejectName);
        await page.getByRole('button',{name:rejectName,exact:true}).waitFor({state:'hidden'});
        id = 2; pending = true;
        await click(confirmName);
        await page.getByRole('button',{name:confirmName,exact:true}).waitFor({state:'hidden'});
        if (!phase1) {
            await page.getByText('Returning to launch automatically. No additional command is required.',{exact:true}).waitFor();
            await page.getByRole('button',{name:'Return to Launch',exact:true}).waitFor({state:'hidden'});
            assert.ok(await page.getByAltText('Live drone camera feed').isVisible());
            await capture('11-confirmed-automatic-return');
            const request = posts.find(([url, payload]) => url === '/command' && payload.type === 'confirm_detection' && payload.params.detection_id === 2);
            assert.equal(request[1].run_id, namedRun);
        }
        const marker = page.locator(phase1 ? 'path[fill="#dc2626"]' : '.fs-map-drone');
        await marker.first().waitFor();
        const attribute = phase1 ? 'd' : 'style';
        const markerPosition = await marker.first().getAttribute(attribute);
        await page.waitForFunction(({selector,attribute,markerPosition}) => {
            const m = document.querySelector(selector);
            return m && m.getAttribute(attribute) !== markerPosition;
        }, {selector:phase1 ? 'path[fill="#dc2626"]' : '.fs-map-drone',attribute,markerPosition});
        if (!phase1) {
            await page.locator('.fs-marker-legend').getByRole('button',{name:'Recorded takeoff',exact:true}).waitFor()
                .catch(error => {throw error});
        }
        await click('Follow Drone');
        await click('Reset View');
        await click('Expand Map');
        await page.getByRole('button',{name:'Restore Map'}).waitFor();
        await page.setViewportSize({width:390,height:800});
        assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
        await page.setViewportSize({width:1280,height:800});
        paused = true;
        await marker.first().waitFor({state:'hidden',timeout:12000});
        paused = false;
        await marker.first().waitFor();
        state = 'ended'; reason = 'person found';
        archiveStatus = 'failed';
        await heading('Mission complete');
        await capture('12-mission-complete');
        for (const end of ['person found','operator']) {
            reason = end;
            if (!phase1 && end === 'operator') {
                run = otherRun;
                archiveStatus = 'saved';
                history.unshift(fixtureArchive(otherRun, false));
                await heading('Mission ended by operator');
                await capture('17-mission-complete-person-not-found');
            }
            await click(phase1 ? 'Review Mission' : 'Review Mission Results');
            if (phase1) {
                await heading(end === 'operator' ? 'Person not found' : 'Person found');
            } else {
                await heading(end === 'operator' ? 'Mission ended by operator' : 'Person found');
                const toggle = page.getByRole('button',{name:'Toggle probability heatmap'});
                await toggle.waitFor();
                assert.equal(await toggle.getAttribute('aria-pressed'),'false');
                await toggle.click();
                assert.equal(await toggle.getAttribute('aria-pressed'),'true');
                await toggle.click();
                assert.match(await page.locator('.fs-events li').filter({visible:true}).first().innerText(), /00m 00s.*Mission started/);
            }
            const pathLayer = page.locator(phase1 ? 'path[stroke="#174c78"]' : 'path[stroke="#285D73"]').first();
            await pathLayer.waitFor();
            if (!phase1) {
                const pathCheckbox = page.getByRole('checkbox',{name:'Recorded flight path'});
                assert.ok(await pathCheckbox.isChecked());
                await pathCheckbox.uncheck();
                await pathLayer.waitFor({state:'detached'});
                await pathCheckbox.check();
                await pathLayer.waitFor();
            }
            await page.locator('.fs-report-metrics').getByText('Completed search cells',{exact:true}).waitFor();
            if (!phase1) {
                await page.evaluate(() => window.scrollTo(0,0));
                const report = page.locator('.fs-report-header');
                await report.getByText('Recorded events',{exact:true}).waitFor();
                const sizes = await page.evaluate(() => {
                    const box = selector => document.querySelector(selector).getBoundingClientRect().toJSON();
                    return {header:box('.fs-report-header'), map:box('.dx-map'), timeline:box('.fs-report-timeline')};
                });
                assert.ok(sizes.header.width > sizes.map.width && sizes.timeline.left > sizes.map.left);
                await capture(end === 'person found' ? '13-results-person-found' : '14-results-person-not-found');
                if (end === 'person found') {
                    await page.setViewportSize({width:1024,height:768});
                    await page.evaluate(() => document.body.style.zoom = '1.25');
                    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
                    await capture('15-results-125-percent');
                    await page.evaluate(() => document.body.style.zoom = '');
                    await page.setViewportSize({width:390,height:800});
                    const stacked = await page.evaluate(() =>
                        document.querySelector('.fs-report-timeline').getBoundingClientRect().top >=
                        document.querySelector('.dx-map').getBoundingClientRect().bottom - 1);
                    assert.ok(stacked);
                    await capture('16-results-narrow');
                    await page.setViewportSize({width:1280,height:800});
                }
            }
            if (phase1) {
                await click('Back to Mission Complete');
            } else {
                if (end === 'person found') {
                    assert.ok(await page.getByRole('button',{name:'Return to Home'}).isDisabled());
                    await capture('21-archive-save-error');
                    await click('Retry Saving Report');
                    await page.getByText('Fixture storage denied. Try again.').waitFor();
                    retryFails = false;
                    history.unshift(fixtureArchive(namedRun, true));
                    await click('Retry Saving Report');
                    await page.getByText('Accepted configuration',{exact:true}).filter({visible:true}).click();
                    await page.getByText('Confirmed detection',{exact:true}).click();
                    await page.getByAltText('Confirmed detection snapshot',{exact:true}).waitFor();
                    await page.getByAltText('Confirmed detection snapshot',{exact:true}).scrollIntoViewIfNeeded();
                    await capture('13b-confirmed-evidence-and-settings');
                }
                await click('Return to Home');
                await heading('Previous mission completed');
                await page.getByText('Fixture reload was rejected. The report is still saved.',{exact:true}).waitFor();
                await capture(end === 'person found' ? '18-ended-home' : '19-ended-home-unsuccessful');
                await page.reload({waitUntil:'domcontentloaded'});
                await heading('Previous mission completed');
                assert.equal(cameraFps,29);
                if (end === 'person found') {
                    await click('View previous results');
                    await heading('Mission results');
                    await page.locator('.fs-report-metrics').waitFor();
                    await click('Return to Home');
                    await heading('Previous mission completed');
                    await page.evaluate(() => sessionStorage.removeItem('dronex.completed.home'));
                    await page.reload({waitUntil:'domcontentloaded'});
                }
            }
        }
        if (!phase1) {
            assert.ok(posts.filter(([url]) => url === '/mission/reload').every(([, body]) =>
                [namedRun, otherRun].includes(body.run_id) && body.controller_instance_id === 'first-instance'));
            state = 'idle'; run = null; pending = false; task = 'probability_search';
            await heading('Plan a search mission');
            assert.ok(await page.getByRole('button',{name:'Create New Mission'}).isDisabled());
            instance = 'fresh-instance'; tick = 0;
            await page.waitForFunction(() => !document.querySelector('#missionName').closest('.fs-welcome').querySelector('button').disabled);
            await capture('20-fresh-controller-idle');
            await heading('Mission history');
            const records = page.locator('.fs-history-list li');
            await records.nth(1).waitFor();
            assert.match(await records.nth(0).innerText(), /Search mission bbbbbbbb.*Mission ended by operator/s);
            assert.match(await records.nth(1).innerText(), /Trail search.*Person found/s);
            await page.setViewportSize({width:390,height:800});
            await page.locator('#history-heading').scrollIntoViewIfNeeded();
            assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
            await capture('22-history-narrow', {fullPage:true});
            await page.setViewportSize({width:1280,height:800});
            const mutations = posts.length;
            const reportMetrics = page.locator('.fs-report-metrics');
            await records.nth(1).getByRole('button').click();
            await heading('Archived mission results');
            await reportMetrics.getByText('7.2%',{exact:true}).waitFor();
            liveGridUnavailable = true;
            await page.reload({waitUntil:'domcontentloaded'});
            await reportMetrics.getByText('7.2%',{exact:true}).waitFor();
            assert.match(page.url(), /#mission-history\/a+$/);
            await click('Toggle probability heatmap');
            await page.locator('path[stroke="#285D73"]').first().waitFor();
            await click('Reset View');
            const fitted = await page.evaluate(()=>[window.fixtureMap.getZoom(),window.fixtureMap.getCenter()]);
            await page.locator('.leaflet-control-zoom-in:visible').click();
            await page.waitForFunction(zoom=>window.fixtureMap.getZoom()===zoom+1,fitted[0]);
            await click('Toggle ten-meter grid');
            assert.equal(await page.getByRole('button',{name:'Toggle probability heatmap'}).getAttribute('aria-pressed'),'true');
            assert.equal(await page.evaluate(()=>window.fixtureMap.getZoom()),fitted[0]+1);
            await click('Toggle ten-meter grid');
            await click('Reset View');
            assert.deepEqual(await page.evaluate(()=>[window.fixtureMap.getZoom(),window.fixtureMap.getCenter()]),fitted);
            await page.getByRole('button',{name:'Last known position',exact:true}).click();
            await page.locator('.leaflet-popup').getByText('Local -18.0, 15.0 m',{exact:false}).waitFor();
            await page.getByRole('button',{name:'Close popup'}).click();
            await page.getByText('Search grid unavailable.',{exact:true}).waitFor({state:'hidden'});
            await page.evaluate(() => window.scrollTo(0,0));
            await capture('23-archived-successful');
            const timeline = page.locator('.fs-report-timeline');
            await timeline.getByText('Accepted configuration',{exact:true}).click();
            await timeline.getByText('Archived ridge notes',{exact:true}).waitFor();
            await page.getByText('Confirmed detection',{exact:true}).click();
            const snapshot = page.getByAltText('Confirmed detection snapshot',{exact:true});
            assert.equal(await snapshot.getAttribute('src'), '/mission-history/' + namedRun + '/snapshot?id=2');
            await snapshot.evaluate(img => img.decode());
            await snapshot.scrollIntoViewIfNeeded();
            await capture('23b-archived-settings-and-evidence', {fullPage:true});
            liveGridUnavailable = false;
            state = 'searching'; run = 'c'.repeat(32);
            await page.waitForTimeout(700);
            await reportMetrics.getByText('7.2%',{exact:true}).waitFor();
            await click('Return to Home');
            await page.locator('.fs-telemetry').getByText('Visited coverage').waitFor();
            assert.equal(posts.length, mutations);
            state = 'idle'; run = null;
            await records.nth(0).getByRole('button').click();
            await heading('Mission ended by operator');
            await reportMetrics.getByText('1.8%',{exact:true}).waitFor();
            assert.equal(await snapshot.count(), 1);
            await snapshot.waitFor({state:'hidden'});
            assert.equal(await timeline.getByText('Archived ridge notes',{exact:true}).count(), 0);
            await page.evaluate(() => window.scrollTo(0,0));
            await capture('24-archived-unsuccessful');
            await click('Return to Home');
            await heading('Mission history');
            assert.equal(posts.length, mutations);
        }
        assert.equal(posts.filter(([url, payload]) => url === '/command' && payload.type === 'return_home').length,0);
        assert.deepEqual(errors,[]);
        console.log((phase1 ? 'Phase 1' : 'Phase 2') + ' rendered Chromium workflow passed.');
    } catch (error) {
        if (page) {
            console.log(await page.locator('.leaflet-tooltip').allTextContents());
            if (process.env.DRONEX_SCREENSHOT) await page.screenshot({path:process.env.DRONEX_SCREENSHOT});
        }
        throw error;
    } finally {
        await browser.close();
    }
}

main().catch(error => { console.error(error, errors); process.exitCode = 1; });
