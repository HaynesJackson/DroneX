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
