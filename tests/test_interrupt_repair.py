"""Minimal #84 admission and controller-race regression tests."""
import importlib,sys,unittest,os
from pathlib import Path
from types import ModuleType,SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/"system/controllers/mavic2pro_patrol"))
sys.path.append(str(Path(os.environ.get("DRONEX_TEST_BASE",HERE))/"system/controllers/mavic2pro_patrol"))
from drone_state import DroneState,MissionState
from mission_config import MissionConfig
import commands
stub=ModuleType("drone");stub.Mavic=object
with patch.dict(sys.modules,{"drone":stub}):api=importlib.import_module("web_api")
class InterruptRepair(unittest.TestCase):
    def setUp(self):
        self.r=SimpleNamespace(state=DroneState(),mission=MissionConfig(),pending_command=None,current_task=SimpleNamespace(name="patrol"))
        self.r.state.mission_state=MissionState.SEARCHING
        api.init(self.r);self.client=api.app.test_client()
    def request(self,kind="investigate"):
        params={"location":[0,0],"radius":10,"timebox":60} if kind=="investigate" else {"coords":[0,0]}
        return self.client.post("/command",json={"type":kind,"params":params})
    def test_pending_interrupt_is_not_overwritten(self):
        self.assertEqual(self.request().status_code,200);pending=self.r.pending_command
        feedback=self.r.state.last_guidance
        self.assertEqual(self.request().status_code,409)
        self.assertIs(self.r.pending_command,pending);self.assertIs(self.r.state.last_guidance,feedback)
        self.assertEqual(self.r.state.last_command_id,1)
    def test_active_interrupt_or_detection_rejects_without_state_changes(self):
        for kind in ("investigate","transit"):
            for state in (MissionState.INVESTIGATING,MissionState.CONFIRMING,MissionState.FOUND):
                self.r.state.mission_state=state
                self.assertEqual(self.request(kind).status_code,409)
                self.assertEqual(self.r.state.last_command_id,0)
        self.r.state.mission_state=MissionState.SEARCHING;self.r.state.detection_pending=True
        self.assertEqual(self.request().status_code,409)
    def test_transit_interrupt_is_detected_even_if_state_says_searching(self):
        self.r.current_task=SimpleNamespace(name="transit")
        self.assertEqual(self.request().status_code,409)
    def test_return_home_blocks_interrupts(self):
        # Low battery keeps mission_state at searching while flying home
        self.r.current_task=SimpleNamespace(name="return_home")
        for kind in ("investigate","transit"):
            self.assertEqual(self.request(kind).status_code,409)
        self.assertEqual(self.r.state.last_command_id,0)
    def test_dispatch_rechecks_admission_after_a_race(self):
        self.r.state.mission_state=MissionState.INVESTIGATING
        task=self.r.current_task
        for kind,params in (("investigate",{"location":[0,0],"radius":10,"timebox":60}),("transit",{"coords":[0,0]})):
            outcome,message=commands.COMMANDS[kind].handler(self.r,params)
            self.assertEqual(outcome,commands.NO_CHANGE);self.assertIs(self.r.current_task,task)
