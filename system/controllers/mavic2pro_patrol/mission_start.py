"""Ready-state admission and controller-thread Start for the probability search."""
from threading import RLock
from urllib.parse import urlsplit
from flask import g, jsonify, request
from drone_state import MissionState
from search_plan import search_plan
from tasks import ProbabilitySearch
from commands import MODIFIER_COMMANDS


class MissionStart:
    def __init__(self):
        self.lock = RLock()
        self.pending = False

    def request(self, robot):
        if robot.state.mission_state != MissionState.READY:
            return 'Mission must be ready before starting.'
        if robot.probability_grid is None or robot.cell_waypoints is None:
            return 'Mission probability map and cell waypoints must be ready before starting.'
        if self.pending:
            return 'Mission start is already pending.'
        if robot.pending_command is not None:
            return 'Wait for the pending command before starting.'
        self.pending = True
        return None

    def consume(self, robot):
        """Called only by the controller while holding lock."""
        if self.pending:
            self.pending = False
            if robot.state.mission_state == MissionState.READY:
                # Build the search on the controller thread after the map is ready
                robot.search_plan = search_plan(robot.probability_grid['probabilities'])
                robot.current_task = ProbabilitySearch(robot.search_plan, robot.cell_waypoints)
                robot.task_stack = []
                robot.state.active_guidance = []
                robot.state.mission_state = MissionState.SEARCHING


_initialization_lock = RLock()


def control_for(robot):
    with _initialization_lock:
        if not hasattr(robot, 'mission_start'):
            robot.mission_start = MissionStart()
        return robot.mission_start


def install_start(app, get_robot):
    def reject(message, status=409):
        return jsonify(status='rejected', errors=[{'field': None, 'message': message}]), status

    @app.before_request
    def serialize_start_configuration():
        if request.method != 'POST' or request.path not in ('/mission', '/command', '/mission/start'):
            return None
        if request.path == '/mission/start':
            expected = request.host_url.rstrip('/')
            if (urlsplit(expected).hostname not in ('localhost', '127.0.0.1', '::1')
                    or request.headers.get('Origin', expected) != expected):
                return reject('Request origin is not authorized.', 403)
            if not request.is_json or not isinstance(request.get_json(silent=True), dict):
                return reject('Start requires a JSON object.', 400)
        robot = get_robot(); control = control_for(robot)
        control.lock.acquire(); g.pbi67_lock = control.lock
        if request.path in ('/mission', '/command') and control.pending:
            return reject('Mission start is pending; wait for the controller.')
        incoming = request.get_json(silent=True)
        if (request.path == '/command' and isinstance(incoming, dict)
                and incoming.get('type') in ('transit', 'investigate')
                and robot.state.mission_state in (MissionState.IDLE, MissionState.READY)):
            return reject('Navigation requires a started mission.')
        if (request.path == '/command' and isinstance(incoming, dict)
                and incoming.get('type') in MODIFIER_COMMANDS
                and robot.state.mission_state in (MissionState.IDLE, MissionState.READY)):
            return reject('Search guidance requires a started mission.')

    @app.teardown_request
    def release_start_lock(error):
        lock = g.pop('pbi67_lock', None)
        if lock is not None: lock.release()

    @app.post('/mission/start')
    def start_mission():
        robot = get_robot()
        error = control_for(robot).request(robot)
        if error: return reject(error)
        return jsonify(status='accepted', mission_state='ready', start_pending=True), 202

    @app.after_request
    def start_status(response):
        if request.path == '/mission' and request.method == 'GET' and response.status_code == 200:
            robot = get_robot()
            with control_for(robot).lock:
                data = response.get_json()
                data['mission_state'] = robot.state.mission_state.value
                data['start_pending'] = control_for(robot).pending
                response.set_data(app.json.dumps(data))
                response.headers['Cache-Control'] = 'no-store'
        return response
