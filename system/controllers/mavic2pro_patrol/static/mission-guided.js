(function (root) {
    'use strict';

    const steps = ['Location', 'Person', 'Environment', 'Drone', 'Review'];
    const stepHeadings = ['Location information', 'Missing person details', 'Environmental conditions',
        'Drone configuration', 'Review your mission'];
    const stepDescriptions = [
        'Specify where and when the missing person was last seen.',
        'Provide known characteristics to help estimate possible movements.',
        'Describe weather conditions that may affect the search.',
        "Set the drone's flight and detection capabilities.",
        'Verify your settings before submitting the configuration.'
    ];
    const fields = [
        ['last_known_position', 'Last known position (m)'], ['minutes_since_seen', 'Minutes since seen'],
        ['person.age_group', 'Age group'], ['person.mobility', 'Mobility'],
        ['person.physical_condition', 'Physical condition'], ['person.mobility_limitations', 'Mobility limitations'],
        ['person.familiar_with_area', 'Familiar with area'], ['person.possible_destinations', 'Possible destinations (m)'],
        ['person.notes', 'Notes'], ['weather.since_disappearance', 'Weather since disappearance'],
        ['weather.current', 'Current weather'], ['drone.start_position', 'Start position (m)'],
        ['drone.max_flight_minutes', 'Maximum flight time (min)'], ['drone.detection_range', 'Detection range (m)'],
        ['drone.speed_mps', 'Travel speed (m/s)'], ['drone.camera_fov_degrees', 'Camera field of view (°)']
    ];
    const nameKey = 'dronex-guided-mission';
    const reloadKey = 'dronex.completed.controller';
    const activeStates = ['searching', 'investigating', 'confirming', 'found'];
    const reloadWindowMs = 45000;
    const eventSeconds = event => event?.simulation_time ?? event?.time;
    const reportHash = /^#mission-history\/([0-9a-f]{32})$/;
    const historyDateFormat = new Intl.DateTimeFormat(undefined, {dateStyle: 'medium', timeStyle: 'short'});

    function stepFor(field) {
        return {person: 1, weather: 2, drone: 3}[field.split('.')[0]] ?? 0;
    }

    function fieldValue(source, path) {
        return path.split('.').reduce((value, key) => value?.[key], source);
    }

    function displayValue(path, value) {
        const units = {'minutes_since_seen': ' min', 'drone.max_flight_minutes': ' min',
            'drone.speed_mps': ' m/s', 'drone.camera_fov_degrees': '°', 'drone.detection_range': ' m'};
        if (Number.isFinite(value)) return value + (units[path] || '');
        if (typeof value === 'string' && path !== 'person.notes' && value) {
            return value[0].toUpperCase() + value.slice(1);
        }
        if (Array.isArray(value)) {
            if (!value.length) return 'None';
            if (Array.isArray(value[0])) return value.map(point => '(' + point.join(', ') + ')').join(', ');
            return value.join(', ');
        }
        return value === undefined ? 'Unavailable' : value === '' ? 'None' : String(value);
    }

    function geographicPoint(point) {
        return Array.isArray(point) && point.length === 2 && point.every(Number.isFinite) &&
            Math.abs(point[0]) <= 90 && Math.abs(point[1]) <= 180;
    }

    function reportData(data) {
        const recorded = Array.isArray(data.events) ? data.events : [];
        return {...data, events: recorded.filter(event => typeof event?.event === 'string')
            .sort((a, b) => (Number.isFinite(a.time) ? a.time : Infinity) - (Number.isFinite(b.time) ? b.time : Infinity)),
            events_available: Array.isArray(data.events),
            path_wgs84: Array.isArray(data.path_wgs84) ? data.path_wgs84.filter(geographicPoint) : []};
    }

    async function historyRequest(path, options, timeoutMs = 8000) {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), timeoutMs);
        try {
            const response = await fetch(path, {...options, cache: 'no-store', signal: controller.signal});
            const data = await response.json();
            if (!response.ok) {
                const error = new Error(data.error || 'Mission history is unavailable.');
                error.archiveStatus = data.archive_status;
                throw error;
            }
            return data;
        } catch (error) {
            if (error.name === 'AbortError') throw new Error('Mission history request timed out.');
            if (error instanceof SyntaxError || error instanceof TypeError) {
                throw new Error('Mission history is unavailable. Check the controller connection.');
            }
            throw error;
        } finally {
            clearTimeout(timeout);
        }
    }

    root.DroneXGuided = app => Object.defineProperties(app, Object.getOwnPropertyDescriptors({
        steps, stepHeadings, stepDescriptions,
        stepIcons: ['pin', 'person', 'weather', 'remote', 'review'],
        nextLabels: ['Next: Person Details', 'Next: Environment', 'Next: Drone Settings', 'Review Mission'],
        reviewedSteps: [],
        presentedDetectionKey: null,
        editingReview: false,
        wizardStep: null,
        draftStarted: false,
        missionName: '',
        runKey: null,
        acceptedRunKey: null,
        missionRequest: 0,
        telemetryRequest: 0,
        resultsRequest: 0,
        resultsOpen: false,
        results: null,
        resultsError: '',
        resultsBusy: false,
        archivedRun: null,
        archivedReport: null,
        archivedError: '',
        archivedBusy: false,
        archivedRequest: 0,
        historyItems: [],
        historyMore: false,
        historySkipped: 0,
        historyBusy: false,
        historyLoaded: false,
        historyError: '',
        historyRequest: 0,
        archiveSavedRun: null,
        archiveRetryBusy: false,
        archiveRetryError: '',
        reloadPreparedFor: null,
        reloadDeadline: 0,
        reloadTimer: null,
        reloadNotice: '',
        controllerInstance: null,
        scenarioDraft: null,
        loadedScenario: '',
        homeRun: null,
        wizardMessage: '',
        gridError: '',
        mapExpanded: false,

        get page() {
            if (this.archivedRun) return 'results';
            if (this.reloadDeadline && !activeStates.includes(this.missionState)) return 'reloading';
            if (this.missionState === 'ended') {
                if (this.resultsOpen) return 'results';
                return this.runKey && this.homeRun === this.runKey ? 'welcome' : 'complete';
            }
            if (activeStates.includes(this.missionState)) return 'live';
            if (this.wizardStep !== null) return 'setup';
            if (this.missionState === 'ready') return 'ready';
            return 'welcome';
        },

        get mapShown() {
            return ['ready', 'live', 'results'].includes(this.page);
        },

        get stageTitle() {
            if (this.archivedRun) return 'Archived mission';
            return {welcome: 'Mission setup', setup: 'Configure mission', ready: 'Ready to launch',
                live: 'Live mission', complete: 'Mission complete', results: 'Mission results',
                reloading: 'Preparing next mission'}[this.page];
        },

        setRun(key) {
            if (this.runKey === key) return;
            const previous = this.runKey;
            this.runKey = key;
            this.archiveRetryError = '';
            this.homeRun = null;
            try {
                if (key && root.sessionStorage.getItem('dronex.completed.home') === key) this.homeRun = key;
                else root.sessionStorage.removeItem('dronex.completed.home');
            } catch {}
            if (previous !== null) this.invalidateGuidance?.();
            this.clearResults();
            this.searchBounds = null;
            if (key !== this.acceptedRunKey) this.acceptedMission = null;
            if (key) {
                try {
                    const saved = JSON.parse(root.sessionStorage.getItem(nameKey));
                    if (key === saved?.runKey) this.missionName = saved.name;
                    else if ((previous || this.missionState !== 'idle') && this.wizardStep === null) this.missionName = '';
                } catch {}
            } else if (previous) {
                this.missionName = '';
                this.wizardStep = null;
                this.draftStarted = false;
                this.clearCompletedScenarioFeedback();
            }
        },

        clearCompletedScenarioFeedback() {
            this.loadedScenario = '';
            this.scenarioDraft = null;
            this.scenarioMessage = '';
            this.scenarioError = false;
            // Revalidate storage rather than hiding a real scenario-list error.
            if (this.missionDefaults) this.refreshScenarios();
        },

        rememberName(key) {
            if (!key) return;
            try {
                root.sessionStorage.setItem(nameKey, JSON.stringify({runKey: key, name: this.missionName.trim()}));
            } catch {}
        },

        startFromWelcome(load) {
            if (!this.canConfigureMission()) return;
            if (this.draftStarted && !root.confirm('Replace your current configuration draft?')) return;
            if (load && !this.loadScenario()) return;
            if (load) this.reviewedSteps = [];
            this.openSetup(!load);
        },

        editReviewStep(step) {
            this.editingReview = true;
            this.goStep(step);
        },

        openSetup(reset = false) {
            if (this.isSubmitting || !['idle', 'ready'].includes(this.missionState)) return;
            if (reset) {
                this.loadedScenario = '';
                this.form = JSON.parse(this.emptyDraft);
                this.scenarioDraft = null;
                this.errors = {};
                this.generalError = '';
                this.submitStatus = '';
            } else if (this.page === 'ready' && this.acceptedMission) {
                this.loadedScenario = '';
                this.form = root.DroneXScenarios.toForm(this.acceptedMission);
                this.scenarioDraft = null;
            }
            if (reset || !this.draftStarted || this.page === 'ready') this.reviewedSteps = [];
            this.editingReview = false;
            this.draftStarted = true;
            this.goStep(0);
        },

        goStep(step, push = true) {
            if (this.isSubmitting || !['idle', 'ready'].includes(this.missionState) ||
                !Number.isInteger(step) || step < 0 || step >= steps.length) return;
            this.wizardStep = step;
            this.wizardMessage = '';
            if (push) root.history?.pushState({dronexStep: step}, '');
            this.$nextTick?.(() => {
                if (this.$refs.setupScroll) this.$refs.setupScroll.scrollTop = 0;
                this.$refs.stepHeading?.focus({preventScroll: true});
            });
        },

        exitSetup() {
            if (this.isSubmitting) return;
            this.wizardStep = null;
            this.wizardMessage = '';
            root.history?.pushState({}, '');
        },

        restoreStep(state) {
            const step = state?.dronexStep;
            if (this.page !== 'setup' || this.isSubmitting) return;
            if (Number.isInteger(step)) this.goStep(step, false);
            else if (this.missionState === 'idle') this.wizardStep = null;
        },

        restoreArchive() {
            const run = reportHash.exec(root.location?.hash || '')?.[1];
            if (run && run !== this.archivedRun) this.openArchive(run, false);
            else if (!run && this.archivedRun) this.closeArchive(false);
        },

        restoreReloadPreparation() {
            try {
                const saved = root.sessionStorage.getItem(reloadKey);
                if (!saved) return;
                if (saved.startsWith('{')) {
                    const preparation = JSON.parse(saved);
                    this.reloadPreparedFor = preparation.instance;
                    this.watchReload(preparation.deadline);
                } else {
                    this.reloadPreparedFor = saved;
                }
            } catch {}
        },

        watchReload(deadline) {
            clearTimeout(this.reloadTimer);
            const remaining = deadline - Date.now();
            if (remaining <= 0) {
                this.reloadDeadline = 0;
                this.reloadNotice = 'A fresh controller has not reconnected yet.';
                return;
            }
            this.reloadDeadline = deadline;
            this.reloadTimer = setTimeout(() => this.watchReload(deadline), remaining);
        },

        acknowledgeFreshIdle(data, tickAdvanced) {
            if (!this.reloadPreparedFor || !tickAdvanced || this.controllerStatus !== 'connected' ||
                data.mission_state !== 'idle' || !data.controller_instance_id ||
                data.controller_instance_id === this.reloadPreparedFor) return;
            this.reloadPreparedFor = null;
            this.reloadDeadline = 0;
            this.reloadNotice = '';
            clearTimeout(this.reloadTimer);
            this.clearCompletedScenarioFeedback();
            try { root.sessionStorage.removeItem(reloadKey); } catch {}
        },

        async refreshHistory(append = false) {
            if (this.page !== 'welcome' || (append && this.historyBusy)) return;
            const sequence = ++this.historyRequest;
            const boundary = append ? this.historyItems.at(-1)?.run_id : null;
            this.historyBusy = true;
            this.historyError = '';
            if (!append) {
                this.historyLoaded = false;
                this.historyMore = false;
                this.historySkipped = 0;
                this.historyItems = [];
            }
            try {
                const query = boundary ? '?before=' + encodeURIComponent(boundary) : '';
                const data = await historyRequest('/mission-history' + query);
                if (sequence !== this.historyRequest) return;
                if (!Array.isArray(data.reports)) throw new Error('Mission history response could not be read.');
                this.historyItems = append ? [...this.historyItems, ...data.reports] : data.reports;
                this.historyMore = data.more === true;
                this.historySkipped = Number.isSafeInteger(data.skipped) ? data.skipped : 0;
                this.historyLoaded = true;
            } catch (error) {
                if (sequence === this.historyRequest) this.historyError = error.message;
            } finally {
                if (sequence === this.historyRequest) this.historyBusy = false;
            }
        },

        async openArchive(run, updateAddress = true) {
            if (!/^[0-9a-f]{32}$/.test(run)) return;
            const sequence = ++this.archivedRequest;
            this.archivedRun = run;
            this.archivedReport = null;
            this.archivedError = '';
            this.archivedBusy = true;
            if (updateAddress && root.location.hash !== '#mission-history/' + run) {
                root.history.pushState({}, '', '#mission-history/' + run);
            }
            this.$nextTick?.(() => {
                root.scrollTo?.(0, 0);
                this.$refs.resultsHeading?.focus({preventScroll: true});
            });
            try {
                const report = await historyRequest('/mission-history/' + run, undefined, 15000);
                if (sequence !== this.archivedRequest) return;
                if (report.run_id !== run || report.mission_state !== 'ended') {
                    throw new Error('The archived report identity could not be verified.');
                }
                this.archivedReport = reportData(report);
            } catch (error) {
                if (sequence === this.archivedRequest) this.archivedError = error.message;
            } finally {
                if (sequence === this.archivedRequest) this.archivedBusy = false;
            }
        },

        closeArchive(updateAddress = true) {
            this.archivedRequest++;
            this.archivedRun = null;
            this.archivedReport = null;
            this.archivedError = '';
            this.archivedBusy = false;
            if (updateAddress) root.history.replaceState({}, '', root.location.pathname + root.location.search);
            this.$nextTick?.(() => {
                if (this.page === 'welcome') this.$refs.historyHeading?.focus();
            });
        },

        get shownResults() { return this.archivedRun ? this.archivedReport : this.results; },
        get reportBusy() { return this.archivedRun ? this.archivedBusy : this.resultsBusy; },
        get reportError() { return this.archivedRun ? this.archivedError : this.resultsError; },
        get reportName() {
            return this.archivedRun ? this.archivedReport?.display_name : this.results?.mission_name || this.missionName.trim();
        },

        retryReport() {
            return this.archivedRun ? this.openArchive(this.archivedRun, false) : this.openResults();
        },

        historyDate(timestamp) {
            const value = timestamp ? Date.parse(timestamp) : NaN;
            return Number.isFinite(value) ? historyDateFormat.format(value) : 'Unavailable';
        },

        nextStep() {
            const invalid = this.$refs.configForm.querySelector('[data-step="' + this.wizardStep + '"] :invalid');
            if (invalid) {
                invalid.reportValidity();
                return;
            }
            const payload = this.buildPayload();
            const pairs = [payload.last_known_position, payload.person?.possible_destinations, null, payload.drone?.start_position];
            const entry = pairs[this.wizardStep];
            const positions = this.wizardStep === 1 ? entry : entry && [entry];
            if (positions?.some(point => !point.every(Number.isFinite))) {
                this.wizardMessage = 'Enter a number for both coordinates, or leave the optional position blank.';
                return;
            }
            if (!this.reviewedSteps.includes(this.wizardStep)) {
                this.reviewedSteps = [...this.reviewedSteps, this.wizardStep];
            }
            const next = this.editingReview ? 4 : this.wizardStep + 1;
            this.editingReview = false;
            this.goStep(next);
        },

        focusFirstError() {
            const field = Object.keys(this.errors)[0];
            if (!field) return;
            this.goStep(stepFor(field), false);
            this.$nextTick?.(() => {
                const inputs = this.$refs.configForm.querySelectorAll('input[x-model], select[x-model], textarea[x-model]');
                const model = 'form.' + field;
                [...inputs].find(input => [model, model + '_x'].includes(input.getAttribute('x-model')) ||
                    (field === 'person.possible_destinations' && input.getAttribute('x-model') === 'dest.x'))?.focus();
            });
        },

        summaryRows(step, accepted = false) {
            const draft = accepted ? (this.page === 'results' ? this.shownResults?.configuration : this.acceptedMission) : this.buildPayload();
            return fields.filter(([path]) => step === null || stepFor(path) === step).map(([path, label]) => {
                const value = fieldValue(draft, path);
                return {path, label, value: displayValue(path, value === undefined && !accepted ? fieldValue(this.missionDefaults, path) : value),
                    source: accepted ? (!this.archivedRun && this.appliedDefaults.includes(path) ? 'Default' : '') :
                        value === undefined ? 'Default' : ''};
            });
        },

        duration(seconds, padded = false) {
            if (!Number.isFinite(seconds) || seconds < 0) return 'Unavailable';
            return String(Math.floor(seconds / 60)).padStart(padded ? 2 : 1, '0') + 'm ' +
                String(Math.floor(seconds % 60)).padStart(2, '0') + 's';
        },

        get returning() {
            return this.telemetry?.current_task === 'return_home';
        },

        revealDetection(active, id, confirmed) {
            const key = active ? this.runKey + ':' + id + ':' + confirmed : null;
            if (key === this.presentedDetectionKey) return;
            this.presentedDetectionKey = key;
            if (active) this.$nextTick?.(() => {
                if (this.$refs.operationsSidebar) this.$refs.operationsSidebar.scrollTop = 0;
            });
        },

        get detectionSnapshotUrl() {
            const id = this.telemetry?.detection_id;
            if (!this.runKey || !Number.isSafeInteger(id)) return null;
            return '/detection/snapshot?id=' + id + '&run_id=' + encodeURIComponent(this.runKey);
        },

        get detectionNeedsReview() {
            return !!this.telemetry?.detection_pending && !this.returning &&
                ['searching', 'investigating', 'confirming'].includes(this.missionState);
        },

        get activityLabel() {
            if (this.returning) return 'Returning to launch';
            if (this.detectionNeedsReview) return 'Detection awaiting review';
            const task = this.telemetry?.current_task;
            return {probability_search: 'Probability-based search', investigate: 'Investigating',
                transit: 'In transit', coverage: 'Coverage search'}[task] ||
                (task ? task[0].toUpperCase() + task.slice(1).replaceAll('_', ' ') : 'Unavailable');
        },

        get outcomeTitle() {
            const source = this.archivedRun ? this.archivedReport : this.results ?? this.telemetry;
            return this.outcomeFor(source);
        },

        outcomeFor(source) {
            const reason = source?.end_reason;
            if (reason === 'area searched' && source.search_complete !== true) {
                return 'Search ended, person not found';
            }
            return {'operator': 'Mission ended by operator', 'low battery': 'Mission ended due to low battery',
                'area searched': 'Search completed, person not found',
                'person found': 'Person found'}[reason] || 'Mission ended';
        },

        displayEvent(text) {
            if (typeof text !== 'string') return '';
            return text
                .replace(/Cell \[(\d+),\s*(\d+)\]/g, (raw, row, col) =>
                    root.DroneXGrid?.cellLabel ? 'Cell ' + root.DroneXGrid.cellLabel(Number(row), Number(col)) : raw)
                .replace(/\((-?\d+\.\d{3,}),\s*(-?\d+(?:\.\d+)?)\)/g, (_, x, y) =>
                    '(' + Number(x).toFixed(2) + ', ' + Number(y).toFixed(2) + ')')
                .replace(/^Cleared 0 exclusions and 0 pending priorities\.$/, 'No cells changed. Cleared active guidance history.');
        },

        timeline(events) {
            const valid = (events || []).filter(event => typeof event?.event === 'string');
            const start = eventSeconds(valid.find(event => event.event === 'mission started' && Number.isFinite(eventSeconds(event)) && eventSeconds(event) >= 0));
            return valid.map((entry, index) => ({...entry, index})).sort((a, b) =>
                (Number.isFinite(eventSeconds(a)) ? eventSeconds(a) : Infinity) -
                (Number.isFinite(eventSeconds(b)) ? eventSeconds(b) : Infinity) ||
                a.index - b.index).map(entry => ({
                    ...entry,
                    elapsed: this.duration(Number.isFinite(eventSeconds(entry)) ? eventSeconds(entry) - start : NaN, true),
                    outcomeLabel: {failed:'Failed', no_change:'No change'}[entry.command?.outcome],
                    icon: /person confirmed/i.test(entry.event) ? '✓' :
                        /detect|battery|fail|interrupt/i.test(entry.event) ? '!' :
                        /going home/i.test(entry.event) ? '↩' : /investigat/i.test(entry.event) ? '◎' : '•',
                    label: entry.event === 'mission started' ? 'Mission started' :
                        this.displayEvent(entry.event).replace(/^going home:/, 'Returning to launch —').replace(/^mission ended:/, 'Mission ended —')
                }));
        },

        prettifyState(value) {
            return value ? value[0].toUpperCase() + value.slice(1) : 'Unavailable';
        },

        measuredValue(value, unit) {
            return Number.isFinite(value) ? value + unit : 'Unavailable';
        },

        get batteryLevel() {
            const value = this.telemetry?.battery_percent ?? this.telemetry?.battery_level;
            return Number.isFinite(value) && value >= 0 && value <= 100 ? value : null;
        },

        get outcomeReason() {
            const source = this.archivedRun ? this.archivedReport : this.results ?? this.telemetry;
            const reason = source?.end_reason;
            if (reason === 'area searched' && source.search_complete !== true) {
                return source.search_exhausted === true
                    ? 'The planner exhausted the remaining reachable cells.' : 'The controller ended the search.';
            }
            return {'operator': 'Operator requested return', 'low battery': 'Low battery',
                'area searched': 'Search area completed', 'person found': 'Person confirmed'}[reason] ??
                (typeof reason === 'string' && reason.trim() ? reason : 'Unavailable');
        },

        get resultDuration() {
            const report = this.shownResults;
            if (Number.isFinite(report?.duration_seconds)) return this.duration(report.duration_seconds);
            const start = report?.events.find(event => event.event === 'mission started');
            const end = report?.events.find(event => event.event.startsWith('mission ended:'));
            return this.duration(end?.time - start?.time);
        },

        get scenarioOrigin() {
            if (!this.loadedScenario) return '';
            const edited = JSON.stringify(this.scenarioDraft) !== JSON.stringify(this.buildPayload());
            return 'Loaded from saved scenario: ' + this.loadedScenario + (edited ? ' (edited)' : '');
        },

        returnHome() {
            if (this.archivedRun) {
                this.closeArchive();
                return;
            }
            if (!this.canReturnFromReport) return;
            const run = this.runKey;
            const instance = this.telemetry?.controller_instance_id;
            this.homeRun = run;
            this.reloadPreparedFor = instance || null;
            this.reloadNotice = '';
            const deadline = Date.now() + reloadWindowMs;
            try {
                root.sessionStorage.setItem('dronex.completed.home', run);
                if (instance) root.sessionStorage.setItem(reloadKey, JSON.stringify({instance, deadline}));
            } catch {}
            this.clearResults();
            if (instance) {
                this.watchReload(deadline);
                this.requestNativeReload(run, instance);
            }
            this.$nextTick?.(() => {
                root.scrollTo?.(0, 0);
                (this.$refs.reloadScreen || this.$refs.endedHome)?.focus();
            });
        },

        get canReturnFromReport() {
            return this.missionState === 'ended' && !!this.runKey && this.results?.run_id === this.runKey
                && this.archiveState === 'saved' && !this.reloadDeadline;
        },

        async requestNativeReload(run, instance) {
            try {
                const result = await historyRequest('/mission/reload', {
                    method:'POST', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({run_id:run, controller_instance_id:instance})
                });
                if (result.status === 'accepted' || this.reloadPreparedFor !== instance) return;
                throw new Error(result.error || 'The controller did not accept native reload.');
            } catch (error) {
                if (error.archiveStatus === 'failed' && this.reloadPreparedFor === instance && this.runKey === run) {
                    clearTimeout(this.reloadTimer);
                    this.reloadDeadline = 0;
                    this.reloadPreparedFor = null;
                    this.homeRun = null;
                    this.archiveSavedRun = null;
                    this.archiveRetryError = error.message;
                    this.telemetry = {...this.telemetry, archive_status:'failed'};
                    try {
                        root.sessionStorage.removeItem(reloadKey);
                        root.sessionStorage.removeItem('dronex.completed.home');
                    } catch {}
                    await this.openResults();
                    return;
                }
                // Flask may already be gone. Continue waiting for the fresh heartbeat
                // when the HTTP result is ambiguous, without repeating the request.
                if (this.reloadPreparedFor === instance && !/unavailable|timed out/i.test(error.message)) {
                    clearTimeout(this.reloadTimer);
                    this.reloadDeadline = 0;
                    this.reloadNotice = error.message;
                    try { root.sessionStorage.setItem(reloadKey, JSON.stringify({instance, deadline:0})); } catch {}
                }
            }
        },

        get archiveState() {
            if (this.runKey && this.archiveSavedRun === this.runKey) return 'saved';
            const telemetryStatus = this.telemetry?.run_id === this.runKey ? this.telemetry.archive_status : null;
            const reportStatus = this.results?.archive_status;
            if (telemetryStatus === 'saved' || reportStatus === 'saved') return 'saved';
            if (telemetryStatus === 'failed' || reportStatus === 'failed') return 'failed';
            return telemetryStatus ?? reportStatus;
        },

        async retrySaveArchive() {
            if (this.archivedRun || this.missionState !== 'ended' || !this.runKey || this.archiveRetryBusy) return;
            const key = this.runKey;
            this.archiveRetryBusy = true;
            this.archiveRetryError = '';
            try {
                const result = await historyRequest('/mission-history/' + encodeURIComponent(key) + '/retry', {method: 'POST'});
                if (result.run_id !== key || result.archive_status !== 'saved') throw new Error('The saved report could not be verified.');
                if (this.runKey === key) this.archiveSavedRun = key;
            } catch (error) {
                if (this.runKey === key) this.archiveRetryError = error.message;
            } finally {
                this.archiveRetryBusy = false;
            }
        },

        get confirmedEvidenceUrl() {
            const evidence = this.shownResults?.confirmed_detection;
            if (this.archivedRun) {
                return this.archivedReport?.evidence_available && Number.isSafeInteger(evidence?.id)
                    ? '/mission-history/' + this.archivedRun + '/snapshot?id=' + evidence.id : null;
            }
            if (!this.runKey || !Number.isSafeInteger(evidence?.id)) return null;
            return '/detection/snapshot?id=' + evidence.id + '&run_id=' + encodeURIComponent(this.runKey);
        },

        eventTime(timestamp) {
            const start = this.shownResults?.events.find(event => event.event === 'mission started');
            return this.duration(Number.isFinite(timestamp) ? timestamp - eventSeconds(start) : NaN, true);
        },

        clearResults() {
            this.resultsRequest++;
            this.resultsOpen = false;
            this.results = null;
            this.resultsError = '';
            this.resultsBusy = false;
        },

        async openResults() {
            if (this.archivedRun || this.missionState !== 'ended' || this.resultsBusy) return;
            const key = this.runKey;
            const request = ++this.resultsRequest;
            this.resultsOpen = true;
            this.$nextTick?.(() => root.scrollTo?.(0, 0));
            this.results = null;
            this.resultsError = '';
            this.resultsBusy = true;
            const controller = new AbortController();
            const timeout = setTimeout(() => controller.abort(), 5000);
            try {
                const response = await fetch('/results', {cache: 'no-store', signal: controller.signal});
                if (!response.ok) throw new Error('The controller could not provide results.');
                const data = await response.json();
                if (data.mission_state !== 'ended' || !key || data.run_id !== key) {
                    throw new Error('Results could not be verified for this mission.');
                }
                if (request !== this.resultsRequest || this.page !== 'results' || this.runKey !== key) return;
                this.results = reportData(data);
            } catch (error) {
                if (request === this.resultsRequest) this.resultsError = error.name === 'AbortError'
                    ? 'The results request timed out. Try again.' : error.message;
            } finally {
                clearTimeout(timeout);
                if (request === this.resultsRequest) this.resultsBusy = false;
            }
        }
    }));
})(globalThis);
