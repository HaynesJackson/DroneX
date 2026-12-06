"""PBI #67 tests use actual Flask routes and the actual controller loop."""
from pathlib import Path
import importlib,json,sys,threading,unittest
from types import SimpleNamespace,ModuleType
from unittest.mock import Mock,patch
import numpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'system/controllers/mavic2pro_patrol'))
from drone_state import DroneState,MissionState
from mission_config import MissionConfig
from mission_start import MissionStart,control_for
from battery import Battery
from mission_log import MissionLog
from tasks import ProbabilitySearch,ReturnHomeTask
stub=ModuleType('drone');stub.Mavic=type('Mavic',(),{})
with patch.dict(sys.modules,{'drone':stub}):web_api=importlib.import_module('web_api')

class StartAPI(unittest.TestCase):
    def setUp(self):
        # These tests should not need a running Webots map supervisor.
        grid={'origin_x':-20,'origin_y':-20,'cell_size':10,'num_rows':4,'num_cols':4,'labels':[[0]*4 for _ in range(4)]}
        for module_name in ('mission_config','probability_map','mission_start'):
            grid_patch=patch(module_name+'.load_grid',return_value=grid)
            grid_patch.start();self.addCleanup(grid_patch.stop)
        local=[[[(-15+10*c),(-15+10*r)] for c in range(4)] for r in range(4)]
        geographic=[[[37.0,-119.0] for c in range(4)] for r in range(4)]
        waypoint_patch=patch('probability_map.ensure_cell_waypoints',return_value={'local':local,'wgs84':geographic})
        waypoint_patch.start();self.addCleanup(waypoint_patch.stop)
        self.robot=SimpleNamespace(state=DroneState(),mission=MissionConfig(),pending_command=None)
        self.robot.current_task=None;self.robot.task_stack=[];self.robot.search_plan=None
        self.robot.current_pose=[0,0,2,0,0,0]
        self.robot.spawn_emitter=Mock();self.robot.spawn_receiver=Mock()
        self.robot.spawn_receiver.getQueueLength.return_value=0
        self.robot.getTime=Mock(return_value=0.0)
        web_api.init(self.robot);self.client=web_api.app.test_client()
    def configure(self):self.assertEqual(self.client.post('/mission',json={}).status_code,200)

    def test_overlapping_ordinary_and_batch_requests_keep_one_command(self):
        from concurrent.futures import ThreadPoolExecutor
        from search_plan import search_plan
        self.configure()
        robot = self.robot
        robot.state.mission_state = MissionState.SEARCHING
        robot.search_plan = search_plan([[.3, .7]])
        entered = threading.Event()
        release = threading.Event()
        record = web_api.record_guidance
        run = robot.mission_log.run_id
        normal = {"type":"prioritize_cell","params":{"cell":[0, 0]},"run_id":run}
        batch = {"type":"exclude_cell","params":{"cell":[0, 1]},"run_id":run,"selection_batch":True}

        def pause_publication(*args):
            entered.set()
            if not release.wait(3):
                raise RuntimeError("Fixture did not release admission")
            return record(*args)

        def submit(command):
            return web_api.app.test_client().post("/command", json=command)

        with ThreadPoolExecutor(max_workers=2) as executor, patch.object(web_api, "record_guidance", pause_publication):
            first = executor.submit(submit, normal)
            try:
                self.assertTrue(entered.wait(2))
                second = executor.submit(submit, batch)
                self.assertFalse(second.done())
            finally:
                release.set()
            self.assertEqual(first.result(timeout=4).status_code, 200)
            self.assertEqual(second.result(timeout=4).status_code, 409)
        self.assertEqual(robot.pending_command["type"], "prioritize_cell")
        self.assertEqual(robot.state.last_command_id, 1)
        self.assertEqual(robot.mission_log.events, [])

    def test_controller_slot_consumption_and_restarted_run_are_serialized(self):
        from concurrent.futures import ThreadPoolExecutor
        import commands
        from search_plan import search_plan
        self.configure()
        robot = self.robot
        controller = control_for(robot)
        robot.state.mission_state = MissionState.SEARCHING
        robot.search_plan = search_plan([[.3, .7]])
        run = robot.mission_log.run_id
        command = {"type":"exclude_cell","params":{"cell":[0, 1]},"run_id":run,"selection_batch":True}
        self.assertEqual(self.client.post("/command", json=command).status_code, 200)
        with ThreadPoolExecutor(max_workers=1) as executor:
            with controller.lock:
                contender = executor.submit(lambda: web_api.app.test_client().post("/command", json=command))
                self.assertFalse(contender.done())
                pending = robot.pending_command
                robot.pending_command = None
                robot.state.detection_pending = True
                commands.dispatch(robot, pending)
            self.assertEqual(contender.result(timeout=3).status_code, 409)
        event = robot.mission_log.events[-1]
        self.assertEqual(event["command"]["outcome"], commands.FAILED)
        self.assertTrue(event["command"]["selection_batch"])
        robot.mission_log = MissionLog()
        robot.state.detection_pending = False
        self.assertEqual(self.client.post("/command", json=command).status_code, 409)
        self.assertEqual(robot.mission_log.events, [])

    def test_batch_rechecks_cell_eligibility_and_logs_processed_no_change(self):
        from search_plan import search_plan
        import commands
        self.configure()
        robot = self.robot
        robot.state.mission_state = MissionState.SEARCHING
        plan = robot.search_plan = search_plan([[0, .1, .4, .5]])
        plan.blocked_cells[(0, 1)] = "terrain"
        plan.completed_cells.add((0, 2))
        run = robot.mission_log.run_id
        for col in (0, 1, 2, 4):
            command = {"type":"exclude_cell","params":{"cell":[0, col]},"run_id":run,"selection_batch":True}
            self.assertEqual(self.client.post("/command", json=command).status_code, 409)
        self.assertEqual(robot.mission_log.events, [])
        command["params"]["cell"] = [0, 3]
        self.assertEqual(self.client.post("/command", json=command).status_code, 200)
        plan.completed_cells.add((0, 3))
        commands.dispatch(robot, robot.pending_command)
        recorded = robot.mission_log.events[-1]
        self.assertEqual(recorded["command"]["outcome"], commands.NO_CHANGE)
        self.assertEqual(recorded["command"]["status"], "processed")
    def test_results_keep_legacy_fields_and_identify_completed_run(self):
        self.configure()
        first = self.client.get('/mission').json['run_id']
        self.configure()
        run = self.client.get('/mission').json['run_id']
        self.assertNotEqual(first, run)
        self.robot.home = None
        self.assertEqual(self.client.get('/results').json, {'status': 'no mission yet'})
        self.robot.home = [0, 0]
        self.robot.state.mission_state = MissionState.ENDED
        self.robot.state.end_reason = 'operator'
        self.robot.search_plan = SimpleNamespace(completed_cells={(2, 1)})
        self.robot.mission_log.add_event(1, 'mission started')
        self.robot.mission_log.add_point(10, 20, 2)
        self.robot.mission_log.add_event(3, 'mission ended: operator')
        coordinate_converter = Mock()
        coordinate_converter.to_latlon.return_value = [37, -119]
        with patch.object(web_api, 'get_map_coordinates', return_value=coordinate_converter):
            response = self.client.get('/results')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.json['run_id'], run)
        self.assertEqual(response.json['mission_state'], 'ended')
        self.assertEqual(response.json['path'], [[10, 20]])
        self.assertEqual(response.json['path_wgs84'], [[37, -119]])
        self.assertEqual(response.json['completed_cells'], [[2, 1]])
        self.assertFalse(response.json['person_found'])
        self.assertEqual(response.json["mission_locations"]["takeoff"], [37, -119])
        coordinate_converter.to_latlon.assert_any_call(0, 0)
        coordinate_converter.to_latlon.assert_any_call(10, 20)
        with patch.object(web_api, 'get_map_coordinates', side_effect=OSError):
            incomplete = self.client.get('/results').json
        self.assertIsNone(incomplete['path_wgs84'])
        self.assertEqual(incomplete['events'], response.json['events'])

    def test_accepted_settings_and_terminal_report_belong_to_the_current_run(self):
        from search_plan import search_plan
        state = self.robot.state
        state.mission = {"last_known_position": [99, 99], "drone": {"start_position": [98, 98]}}
        self.assertEqual(self.client.get("/state").json["mission_locations"], {})
        one = self.client.post("/mission", json={"last_known_position": [-5, 1]}).json
        two = self.client.post("/mission", json={
            "last_known_position": [4, 6], "drone": {"start_position": [1, 2]}
        }).json
        self.assertNotEqual(one["run_id"], two["run_id"])
        self.assertEqual(self.robot.mission.to_dict(), two["mission"])
        converter = Mock()
        converter.to_latlon.side_effect = lambda x, y: (37 + y / 1000, -119 + x / 1000)
        with patch.object(web_api, "get_map_coordinates", return_value=converter):
            ready = self.client.get("/state").json
            self.assertEqual(ready["run_id"], two["run_id"])
            self.assertEqual(ready["mission_locations_local"], {
                "last_known": [4, 6], "configured_launch": [1, 2]
            })
            self.assertEqual(ready["mission_locations"]["last_known"], [37.006, -118.996])
            state.mission_state = MissionState.SEARCHING
            self.robot.home = [0, -2]
            state.detection_location = [3, 8, 11]
            live = self.client.get("/state").json
            self.assertEqual(live["mission_locations_local"]["takeoff"], [0, -2])
            self.assertEqual(live["mission_locations_local"]["detection"], [3, 8, 11])
            state.detection_location = [None, 8, 11]
            self.assertNotIn("detection", self.client.get("/state").json["mission_locations"])
            state.end_reason = "operator"
            self.robot.search_plan = search_plan([[.8, .2]])
            self.robot.search_plan.completed_cells.add((0, 0))
            log = self.robot.mission_log
            log.terminal = log.capture_report(self.robot)
            state.mission_state = MissionState.ENDED
            self.robot.search_plan.completed_cells.clear()
            self.robot.probability_grid["probabilities"][0][0] = 0
            self.robot.home = [9, 9]
            report = self.client.get("/results").json
            self.assertEqual(report["run_id"], two["run_id"])
            self.assertEqual(report["configuration"], two["mission"])
            self.assertEqual(report["completed_cells"], [[0, 0]])
            self.assertEqual(report["probabilities"], log.terminal["probabilities"])
            self.assertEqual(report["mission_locations_local"]["takeoff"], [0, -2])
            self.assertEqual(state.mission["last_known_position"], [99, 99])
            restarted = SimpleNamespace(state=DroneState(), mission=MissionConfig(), mission_log=MissionLog(), home=None)
            web_api.init(restarted)
            self.assertEqual(self.client.get("/state").json["mission_locations"], {})
            self.assertIsNone(self.client.get("/state").json["run_id"])
            self.assertEqual(self.client.get("/results").json, {"status": "no mission yet"})

    def test_detection_snapshot_and_queued_decisions_are_bound_to_evidence(self):
        import commands
        self.configure()
        state = self.robot.state
        run = self.robot.mission_log.run_id
        state.mission_state = MissionState.SEARCHING
        state.detection_pending = True
        state.detection_id = 7
        state.detection_jpg = b"evidence-7"
        snapshot = self.client.get(f"/detection/snapshot?id=7&run_id={run}")
        self.assertEqual(snapshot.data, b"evidence-7")
        self.assertEqual(snapshot.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get(f"/detection/snapshot?id=6&run_id={run}").status_code, 404)
        self.assertEqual(self.client.get("/detection/snapshot?id=7&run_id=previous").status_code, 404)
        for command in ("confirm_detection", "reject_detection"):
            stale = {"type": command, "run_id": run, "params": {"detection_id": 6}}
            self.assertEqual(self.client.post("/command", json=stale).status_code, 409)
            stale = {"type": command, "run_id": "previous", "params": {"detection_id": 7}}
            self.assertEqual(self.client.post("/command", json=stale).status_code, 409)
            valid = {"type": command, "run_id": run, "params": {"detection_id": 7}}
            self.assertEqual(self.client.post("/command", json=valid).status_code, 200)
            state.detection_id = 8
            commands.dispatch(self.robot, self.robot.pending_command)
            self.assertEqual(state.last_guidance["outcome"], commands.NO_CHANGE)
            self.assertTrue(state.detection_pending)
            self.robot.pending_command = None
            state.detection_id = 7
        self.assertEqual(self.client.post("/command", json={"type": "reject_detection", "params": {}}).status_code, 200)
        self.assertEqual(self.robot.pending_command["params"]["detection_id"], 7)
        self.assertEqual(self.robot.pending_command["run_id"], run)


    def test_final_investigation_geometry_and_batch_admission(self):
        import commands
        self.configure()
        robot = self.robot
        robot.state.mission_state = MissionState.INVESTIGATING
        robot.state.current_task = "investigate"
        robot.state.current_task_progress = {"center": [-2.125, 4.4], "radius": 12, "time_left": 41}
        robot.current_task = SimpleNamespace(name="investigate")
        with patch.object(web_api, "get_map_coordinates") as coordinates:
            coordinates.return_value.to_latlon.return_value = [37, -119]
            self.assertEqual(self.client.get("/state").json["investigation"], {
                "center_local": [-2.125, 4.4], "center_wgs84": [37, -119], "radius": 12
            })
            robot.state.current_task = "return_home"
            self.assertIsNone(self.client.get("/state").json["investigation"])
        robot.state.current_task = "investigate"
        from search_plan import search_plan
        robot.search_plan = search_plan([[.1, .9]])
        command = {"type": "exclude_cell", "params": {"cell": [0, 1]},
                   "run_id": robot.mission_log.run_id, "selection_batch": True}
        self.assertEqual(self.client.post("/command", json=command).status_code, 200)
        robot.state.detection_pending = True
        commands.dispatch(robot, robot.pending_command)
        self.assertEqual(robot.state.last_guidance["outcome"], commands.FAILED)
        robot.pending_command = None
        self.assertEqual(self.client.post("/command", json=command).status_code, 409)

    def test_final_report_reopens_only_the_retained_confirmed_snapshot(self):
        import commands
        self.configure()
        robot = self.robot
        state = robot.state
        state.mission_state = MissionState.SEARCHING
        state.detection_id = 3
        state.detection_pending = True
        state.detection_jpg = b"confirmed-evidence"
        state.detection_confidence = .83
        state.detection_location = [1, 2, 3]
        robot.home = [0, 0]
        robot.return_home = Mock()
        log = robot.mission_log
        state.detection_captured_at = 11.25
        state.detection_detected_at = 14.75
        robot.getTime.return_value = 18.5
        commands.handle_confirm_detection(robot, {"detection_id": 3})
        log.terminal = log.capture_report(robot)
        state.mission_state = MissionState.ENDED
        state.detection_id = 4
        state.detection_jpg = b"unrelated-evidence"
        report = self.client.get("/results").json
        self.assertEqual(report["confirmed_detection"]["captured_at"], 11.25)
        self.assertEqual(report["confirmed_detection"]["detected_at"], 14.75)
        self.assertEqual(report["confirmed_detection"]["confirmed_at"], 18.5)
        self.assertEqual(report["confirmed_detection"]["location"], [1, 2, 3])
        url = f"/detection/snapshot?run_id={log.run_id}&id="
        self.assertEqual(self.client.get(url + "3").data, b"confirmed-evidence")
        self.assertEqual(self.client.get(url + "4").status_code, 404)
        robot.mission_log = MissionLog()
        self.assertEqual(self.client.get(url + "3").status_code, 404)

    def test_start_ready_without_review_tokens_and_controller_ack(self):
        self.configure();reply=self.client.post('/mission/start',json={})
        self.assertEqual(reply.status_code,202);self.assertTrue(reply.json['start_pending'])
        self.assertEqual(self.robot.state.mission_state,MissionState.READY)
        self.assertTrue(self.client.get('/mission').json['start_pending'])
        with control_for(self.robot).lock:control_for(self.robot).consume(self.robot)
        self.assertEqual(self.robot.state.mission_state,MissionState.READY)
        self.assertTrue(self.client.get('/mission').json['start_pending'])
        self.assertIsNone(self.robot.current_task)
        self.assertIsNone(self.robot.search_plan)
        self.robot.spawn_emitter.send.assert_called_once()
        self.robot.spawn_receiver.getQueueLength.return_value=1
        self.robot.spawn_receiver.getString.return_value=json.dumps({'id':control_for(self.robot).spawn_id})
        with control_for(self.robot).lock:control_for(self.robot).consume(self.robot)
        self.assertEqual(self.robot.state.mission_state,MissionState.SEARCHING)
        self.assertIsInstance(self.robot.current_task,ProbabilitySearch)
        self.robot.steer_toward=Mock(return_value=(0.2,-0.5,False))
        self.robot.current_task.step(self.robot)
        self.robot.steer_toward.assert_called_once_with([5,5])
        self.assertFalse(self.client.get('/mission').json['start_pending'])
    def test_missing_probability_map_or_waypoints_blocks_start(self):
        self.configure()
        for attribute in ('probability_grid','cell_waypoints'):
            with self.subTest(attribute=attribute):
                original=getattr(self.robot,attribute)
                setattr(self.robot,attribute,None)
                self.assertEqual(self.client.post('/mission/start',json={}).status_code,409)
                self.assertFalse(control_for(self.robot).pending)
                self.assertIsNone(self.robot.current_task)
                setattr(self.robot,attribute,original)
        self.robot.spawn_emitter.send.assert_not_called()
    def test_placement_timeout_retry_waits_for_new_ack_before_searching(self):
        self.configure();self.client.post('/mission/start',json={})
        control=control_for(self.robot)
        with control.lock:control.consume(self.robot)
        old_spawn_id=control.spawn_id
        self.robot.getTime.return_value=5.0
        with control.lock:control.consume(self.robot)
        status=self.client.get('/mission').json
        self.assertFalse(status['start_pending'])
        self.assertIn('timed out',status['start_error'])
        self.assertEqual(self.robot.state.mission_state,MissionState.READY)
        self.assertIsNone(self.robot.current_task)
        self.assertIsNone(self.robot.search_plan)

        self.assertEqual(self.client.post('/mission/start',json={}).status_code,202)
        self.assertIsNone(control.error)
        with control.lock:control.consume(self.robot)
        self.assertNotEqual(control.spawn_id,old_spawn_id)
        self.assertEqual(self.robot.spawn_emitter.send.call_count,2)
        self.robot.spawn_receiver.getQueueLength.side_effect=[1,0]
        self.robot.spawn_receiver.getString.return_value=json.dumps({'id':old_spawn_id})
        with control.lock:control.consume(self.robot)
        self.assertTrue(control.pending)
        self.assertEqual(self.robot.state.mission_state,MissionState.READY)
        self.assertIsNone(self.robot.current_task)
        self.assertIsNone(self.robot.search_plan)

        self.robot.spawn_receiver.getQueueLength.side_effect=None
        self.robot.spawn_receiver.getQueueLength.return_value=1
        self.robot.spawn_receiver.getString.return_value=json.dumps({'id':control.spawn_id})
        with control.lock:control.consume(self.robot)
        self.assertEqual(self.robot.state.mission_state,MissionState.SEARCHING)
        self.assertIsInstance(self.robot.current_task,ProbabilitySearch)
        self.assertFalse(control.pending)
    def test_nonready_states_rejected_without_mutation(self):
        for state in MissionState:
            if state==MissionState.READY:continue
            self.robot.state.mission_state=state
            self.assertEqual(self.client.post('/mission/start',json={}).status_code,409)
            self.assertEqual(self.robot.state.mission_state,state)
            self.assertFalse(control_for(self.robot).pending)
    def test_duplicates_and_configuration_race_are_blocked(self):
        self.configure();self.client.post('/mission/start',json={})
        self.assertEqual(self.client.post('/mission/start',json={}).status_code,409)
        self.assertEqual(self.client.post('/mission',json={'minutes_since_seen':5}).status_code,409)
        self.assertEqual(self.robot.mission.to_dict()['minutes_since_seen'],0)
    def test_pending_command_blocks_start_and_idle_transit_is_rejected(self):
        command={'type':'transit','params':{'coords':[1,2]}}
        self.assertEqual(self.client.post('/command',json=command).status_code,409)
        self.assertIsNone(self.robot.pending_command)
        self.configure();self.robot.pending_command=command
        self.assertEqual(self.client.post('/mission/start',json={}).status_code,409)
        self.assertEqual(self.robot.pending_command,command)
    def test_unrelated_active_transit_is_preserved(self):
        self.robot.state.mission_state=MissionState.SEARCHING
        self.assertEqual(self.client.post('/command',json={'type':'transit','params':{'coords':[1,2]}}).status_code,200)
        self.assertEqual(self.robot.state.last_command_id,1)
    def test_concurrent_starts_only_one_acceptance(self):
        self.configure();barrier=threading.Barrier(2);codes=[]
        def send():
            with web_api.app.test_client() as client:
                barrier.wait();codes.append(client.post('/mission/start',json={}).status_code)
        threads=[threading.Thread(target=send) for _ in range(2)]
        for thread in threads:thread.start()
        for thread in threads:thread.join()
        self.assertEqual(sorted(codes),[202,409])
    def test_malformed_and_foreign_origin_start(self):
        self.configure()
        for body in ('[]','null','bad'):
            self.assertEqual(self.client.post('/mission/start',data=body,content_type='application/json').status_code,400)
        self.assertEqual(self.client.post('/mission/start',json={},headers={'Origin':'https://other.example'}).status_code,403)
        self.assertFalse(control_for(self.robot).pending)

class StartController(unittest.TestCase):
    def run_start_loop(self,battery_percent=100):
        controller=ModuleType('controller');controller.Robot=object
        detector=ModuleType('person_detection');detector.PersonDetector=Mock()
        with patch.dict(sys.modules,{'controller':controller,'person_detection':detector}):
            spec=importlib.util.spec_from_file_location('pbi67_real_drone',Path(__file__).resolve().parents[1]/'system/controllers/mavic2pro_patrol/drone.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        robot=module.Mavic.__new__(module.Mavic);robot.state=DroneState();robot.mission_start=MissionStart()

        # Provide mission and camera devices for the characteristics adapter.
        robot.mission = MissionConfig()
        robot.camera = Mock()
        robot.camera.getMinFov.return_value = numpy.radians(20)
        robot.camera.getMaxFov.return_value = numpy.radians(90)
        robot.camera.getFov.return_value = numpy.radians(45)
        robot.pending_command=None;robot.time_step=8;robot.task_stack=[]
        robot.probability_grid={'origin_x':-5,'origin_y':-5,'cell_size':10,
            'num_rows':2,'num_cols':3,'probabilities':[[0,0,0],[0,0,1.0]]}
        robot.cell_waypoints=[[[0,0],[10,0],[20,0]],[[0,10],[10,10],[20,10]]]
        robot.search_plan=None;robot.steer_toward=Mock(return_value=(0.2,-0.5,False))
        robot.steer_search_toward=Mock(return_value=(0.2,-0.5,False))
        robot.search_area={'center':[0,0],'radius':20,'x_min':-20,'y_min':-20,'width':40,'height':40}
        robot.spawn_emitter=Mock();robot.spawn_receiver=Mock()
        robot.spawn_receiver.getQueueLength.return_value=0
        robot.home=None;robot.battery=Battery();robot.battery.percent=battery_percent
        robot.landing=False;robot.end_reason=None
        robot.mission_log=MissionLog()
        robot.imu=Mock();robot.imu.getRollPitchYaw.return_value=[0,0,0]
        robot.gps=Mock();robot.gps.getValues.return_value=[0,0,2]
        robot.gps.WGS84=1;robot.gps.getCoordinateSystem.return_value=0
        robot.ground_sensor=Mock();robot.ground_sensor.getValue.return_value=10
        robot.ground_sensor.getMaxValue.return_value=100
        robot.target_altitude=None;robot.coverage=Mock()
        robot.gyro=Mock();robot.gyro.getValues.return_value=[0,0,0]
        robot.lidar=Mock();robot.obstacle_avoider=Mock()
        robot.obstacle_avoider.update.return_value=False
        robot.obstacle_avoider.override.side_effect=lambda y,p:(y,p)
        robot.person_detector=Mock();robot.current_task=None
        motors=[Mock() for _ in range(4)];robot.front_left_motor,robot.front_right_motor,robot.rear_left_motor,robot.rear_right_motor=motors
        count=0;robot.getTime=lambda:float(count)
        def step(_):
            nonlocal count
            count+=1
            if count==2:robot.state.mission_state=MissionState.READY
            if count==3:
                self.assertIsNone(robot.current_task)
                robot.steer_toward.assert_not_called()
                robot.steer_search_toward.assert_not_called()
                self.assertTrue(all(m.setVelocity.call_args.args==(0,) for m in motors))
                self.assertIsNone(robot.mission_start.request(robot))
            if count==4:
                self.assertIsNone(robot.current_task)
                self.assertIsNone(robot.search_plan)
                robot.steer_toward.assert_not_called()
                robot.steer_search_toward.assert_not_called()
                robot.person_detector.update.assert_not_called()
                self.assertEqual(robot.battery.percent,battery_percent)
                self.assertTrue(all(m.setVelocity.call_args.args==(0,) for m in motors))
                robot.spawn_receiver.getQueueLength.return_value=1
                robot.spawn_receiver.getString.return_value=json.dumps({'id':robot.mission_start.spawn_id})
            return -1 if count==5 else 0
        robot.step=step
        grid={'origin_x':-20,'origin_y':-20,'cell_size':10,'num_rows':4,'num_cols':4,'labels':[[0]*4 for _ in range(4)]}
        with patch('mission_start.load_grid',return_value=grid):robot.run()
        self.assertEqual(robot.state.mission_state,MissionState.SEARCHING)
        self.assertEqual(robot.home,[0,0])
        self.assertLess(robot.battery.percent,battery_percent)
        self.assertEqual(robot.person_detector.update.call_count,1)
        self.assertNotEqual(motors[0].setVelocity.call_args.args,(0,))
        return robot
    def test_real_loop_motors_tasks_and_detection_wait_for_start(self):
        robot=self.run_start_loop()
        self.assertIsInstance(robot.current_task,ProbabilitySearch)
        robot.steer_search_toward.assert_called_once_with([20,10])
        self.assertEqual(robot.state.current_task,'probability_search')
        progress=robot.state.current_task_progress
        self.assertEqual(progress['target_cell'],[1,2])
        self.assertEqual(progress['phase'],'transit')
        self.assertFalse(progress['arrived']);self.assertFalse(progress['search_complete'])
        self.assertEqual(progress['completed_cells'],0)
        self.assertEqual(progress['blocked_cells'],0)
    def test_low_battery_returns_home_after_probability_search_starts(self):
        robot=self.run_start_loop(battery_percent=20)
        self.assertIsInstance(robot.current_task,ReturnHomeTask)
        self.assertIsNotNone(robot.search_plan)
        self.assertEqual(robot.task_stack,[])
        self.assertTrue(robot.state.low_battery)
        robot.steer_toward.assert_called_once_with([0,0])
        self.assertEqual(robot.state.current_task,'return_home')
        self.assertEqual(robot.state.current_task_progress,{'home':[0,0]})
