const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
function loadUI(extra = {}) {
    const registrations = {}, events = {};
    const html = fs.readFileSync(path.join(__dirname, '../system/controllers/mavic2pro_patrol/templates/index.html'), 'utf8');
    const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]);
    const context = {
        document: {addEventListener: (name, fn) => fn()},
        Alpine: {data: (name, fn) => {registrations[name] = fn;}},
        console, AbortController, setTimeout, clearTimeout, setInterval, clearInterval,
        performance: {now: () => 0}, ...extra
    };
    context.window = context;
    vm.runInNewContext(scripts.join('\n'), context);
    const app = registrations.missionApp();
    app.$dispatch = (name, detail) => {events[name] = detail;};
    return {app, registrations, events, context, html};
}
module.exports = {loadUI};
