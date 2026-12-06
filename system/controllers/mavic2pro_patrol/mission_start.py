"""Ready-state admission and controller-thread Start for the probability search."""
import json
import uuid
from threading import RLock
from time import monotonic
from urllib.parse import urlsplit
from flask import g, jsonify, request
from drone_state import MissionState
from search_plan import search_plan
from tasks import ProbabilitySearch
from probability_map import load_grid, GRID_PATH
from spawn_location import random_spawn_position


class MissionStart:
    def __init__(self):
        self.lock = RLock()
        self.pending = False
        self.spawn_id = None
        self.spawn_started = 0.0
        self.error = None
        self.reload_request = None
        self.reload_sent = False
        self.reload_deadline = 0

    def request(self, robot):
        if robot.state.mission_state != MissionState.READY:
            return 'Mission must be ready before starting.'
        if robot.probability_grid is None or robot.cell_waypoints is None:
            return 'Mission probability map and cell waypoints must be ready before starting.'
        if self.pending:
            return 'Mission start is already pending.'
        if robot.pending_command is not None:
            return 'Wait for the pending command before starting.'
        if robot.search_area is None:
            return 'Submit a mission with a search area before starting.'
        self.pending = True
        self.spawn_id = None
        self.error = None
        return None

    def consume(self, robot):
        """Called only by the controller while holding lock."""
        if not self.pending:
            return
        if robot.state.mission_state != MissionState.READY:
            self.pending = False
            return

        if self.spawn_id is None:
            try:
                position = random_spawn_position(robot.search_area, load_grid(GRID_PATH))
            except (OSError, ValueError) as error:
                self.error = str(error)
                self.pending = False
                return
            self.spawn_id = uuid.uuid4().hex
            self.spawn_started = robot.getTime()
            robot.spawn_emitter.send(json.dumps({"id": self.spawn_id, "position": position}).encode())

        # Wait until the supervisor has placed the person before starting flight
        while robot.spawn_receiver.getQueueLength() > 0:
            reply = json.loads(robot.spawn_receiver.getString())
            robot.spawn_receiver.nextPacket()
            if reply["id"] == self.spawn_id:
                # Build the search on the controller thread after person placement
                robot.search_plan = search_plan(robot.probability_grid['probabilities'])
                robot.current_task = ProbabilitySearch(
                    robot.search_plan, robot.cell_waypoints, grid=robot.probability_grid)
                robot.task_stack = []
                self.pending = False
                robot.state.mission_state = MissionState.SEARCHING
                return

        if robot.getTime() - self.spawn_started >= 5.0:
            self.pending = False
            self.error = 'Person placement timed out. Check the person supervisor and try again.'

    def consume_reload(self, robot):
        """Publish at most one native reload, from the Webots controller thread."""
        if self.reload_request is None or self.reload_sent:
            return
        if monotonic() >= self.reload_deadline:
            self.reload_sent = True
            return
        log = robot.mission_log
        if (robot.state.mission_state != MissionState.ENDED or self.pending
                or log.run_id != self.reload_request["run_id"] or log.archive_status != "saved"):
            return
        # A disconnected client cannot tell whether an emitter message was sent.
        # Never replay it automatically or on another HTTP request.
        self.reload_sent = True
        robot.spawn_emitter.send(json.dumps(self.reload_request).encode())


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
        if request.method != 'POST' or request.path not in ('/mission', '/mission/start'):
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
        if request.path == '/mission' and control.pending:
            return reject('Mission start is pending; wait for the controller.')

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
                data['start_error'] = control_for(robot).error
                response.set_data(app.json.dumps(data))
                response.headers['Cache-Control'] = 'no-store'
        return response
