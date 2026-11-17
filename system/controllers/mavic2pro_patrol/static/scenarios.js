(function(root) {
    'use strict';
    const KEY = 'dronex.scenarios.v1';
    const clone = value => JSON.parse(JSON.stringify(value));
    const object = value => value && typeof value === 'object' && !Array.isArray(value);
    const point = value => Array.isArray(value) && value.length === 2 &&
        value.every(v => typeof v === 'number' && Number.isFinite(v));

    function validateSnapshot(mission, defaults) {
        function check(value, template, path) {
            if (object(template)) {
                if (!object(value) || Object.keys(value).length !== Object.keys(template).length ||
                        Object.keys(template).some(key => !Object.hasOwn(value, key))) {
                    throw Error('Scenario fields are missing or outdated. Save it again with the current form.');
                }
                for (const key of Object.keys(template)) check(value[key], template[key], path + '.' + key);
            } else if (Array.isArray(template)) {
                if (path === '.person.possible_destinations') {
                    if (!Array.isArray(value) || !value.every(point)) throw Error('Possible destinations must contain numeric X/Y pairs.');
                } else if (!point(value)) throw Error('Positions must contain numeric X/Y pairs.');
            } else if (typeof value !== typeof template || (typeof value === 'number' && !Number.isFinite(value))) {
                throw Error('Invalid scenario value for ' + path.slice(1) + '. Correct the form before saving.');
            }
        }
        check(mission, defaults, '');
        return clone(mission);
    }

    function effectiveMission(payload, defaults) {
        if (!object(defaults)) throw Error('Mission defaults are not available yet. Try again when connected.');
        const result = clone(defaults);
        for (const [key, value] of Object.entries(payload)) {
            if (!Object.hasOwn(result, key)) throw Error('Unknown mission field: ' + key);
            if (object(result[key])) {
                if (!object(value)) throw Error('Invalid mission group: ' + key);
                for (const [field, item] of Object.entries(value)) {
                    if (!Object.hasOwn(result[key], field)) throw Error('Unknown mission field: ' + key + '.' + field);
                    result[key][field] = item;
                }
            } else result[key] = value;
        }
        return validateSnapshot(result, defaults);
    }

    class ScenarioStore {
        constructor(storage, defaults) {this.storage = storage; this.defaults = defaults;}
        read() {
            const text = this.storage.getItem(KEY);
            if (text === null) return {version: 1, scenarios: []};
            let data;
            try {data = JSON.parse(text);} catch (e) {throw Error('Saved scenarios could not be read. Stored data has not been changed.');}
            if (!object(data) || data.version !== 1 || !Array.isArray(data.scenarios)) {
                throw Error('Saved scenario format is unsupported. Stored data has not been changed.');
            }
            return data;
        }
        valid(entry) {
            if (!object(entry) || typeof entry.name !== 'string' || !entry.name.trim() || entry.name.length > 80) return false;
            try {validateSnapshot(entry.mission, this.defaults); return true;} catch (e) {return false;}
        }
        list() {
            const all = this.read().scenarios;
            return {names: all.filter(entry => this.valid(entry)).map(entry => entry.name),
                invalid: all.some(entry => !this.valid(entry))};
        }
        save(name, payload) {
            name = typeof name === 'string' ? name.trim() : '';
            if (!name || name.length > 80) throw Error('Enter a scenario name from 1 to 80 characters.');
            const data = this.read();
            if (data.scenarios.some(entry => typeof entry?.name === 'string' &&
                    entry.name.trim().toLowerCase() === name.toLowerCase())) {
                throw Error('A scenario with that name already exists. Choose another name.');
            }
            const mission = effectiveMission(payload, this.defaults);
            data.scenarios.push({name, mission});
            try {this.storage.setItem(KEY, JSON.stringify(data));}
            catch (e) {throw Error('Could not save the scenario. Browser storage is unavailable or full.');}
            return name;
        }
        load(name) {
            const entries = this.read().scenarios.filter(entry => entry?.name === name);
            if (entries.length !== 1 || !this.valid(entries[0])) throw Error('This scenario is missing, invalid or outdated.');
            return validateSnapshot(entries[0].mission, this.defaults);
        }
    }

    function toForm(mission) {
        const form = clone(mission);
        for (const [field, key] of [['last_known_position', null], ['start_position', 'drone']]) {
            const group = key ? form[key] : form;
            group[field + '_x'] = String(group[field][0]);
            group[field + '_y'] = String(group[field][1]);
            delete group[field];
        }
        form.minutes_since_seen = String(form.minutes_since_seen);
        for (const key of ['max_flight_minutes', 'detection_range', 'speed_mps', 'camera_fov_degrees']) {
            form.drone[key] = String(form.drone[key]);
        }
        form.person.possible_destinations = form.person.possible_destinations.map(p => ({x: String(p[0]), y: String(p[1])}));
        return form;
    }
    const api = {ScenarioStore, effectiveMission, validateSnapshot, toForm, KEY};
    if (typeof module !== 'undefined') module.exports = api;
    root.DroneXScenarios = api;
})(globalThis);
