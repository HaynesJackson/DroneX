"""#84: modifiers are recorded in active_guidance without touching current_task."""
import importlib
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "system/controllers/mavic2pro_patrol"))
from drone_state import DroneState, MissionState
from mission_config import MissionConfig
from search_plan import search_plan
import commands

stub = ModuleType("drone")
stub.Mavic = object
with patch.dict(sys.modules, {"drone": stub}):
    api = importlib.import_module("web_api")


class Modifiers(unittest.TestCase):
    def setUp(self):
        # 2x3 grid of cells, 10 m apart: row 0 at y=0, row 1 at y=10
        waypoints = [[[0, 0], [10, 0], [20, 0]],
                     [[0, 10], [10, 10], [20, 10]]]
        self.search = SimpleNamespace(name="probability_search")
        self.r = SimpleNamespace(
            state=DroneState(), mission=MissionConfig(), pending_command=None,
            current_task=self.search, task_stack=[],
            search_plan=search_plan([[0.1] * 3, [0.1] * 3]), cell_waypoints=waypoints)
        self.r.state.mission_state = MissionState.SEARCHING
        api.init(self.r)
        self.client = api.app.test_client()

    def dispatch(self, kind, params, command_id=1):
        commands.dispatch(self.r, {"type": kind, "params": params, "command_id": command_id})

    def test_modifiers_keep_current_task_and_show_in_active_guidance(self):
        self.dispatch("prioritize_area", {"location": [0, 0], "radius": 5}, 1)
        self.dispatch("suggest_direction", {"heading": 90}, 2)
        self.dispatch("exclude_area", {"location": [0, 0], "radius": 5}, 3)
        self.assertIs(self.r.current_task, self.search)
        self.assertEqual(self.r.task_stack, [])
        self.assertEqual([g["type"] for g in self.r.state.active_guidance],
                         ["prioritize_area", "suggest_direction", "exclude_area"])
        self.assertEqual(self.r.state.active_guidance[2]["command_id"], 3)

    def test_exclude_area_excludes_cells_inside_the_circle(self):
        self.r.search_plan.prioritize_cell((0, 1))
        self.r.search_plan.prioritize_cell((1, 2))
        self.dispatch("exclude_area", {"location": [0, 0], "radius": 10})
        # (0,0) is at the center; (0,1) and (1,0) are exactly 10 m away
        self.assertEqual(self.r.search_plan.excluded_cells, {(0, 0), (0, 1), (1, 0)})
        self.assertEqual(self.r.search_plan.prioritized_cells, [[1, 2]])
        self.assertEqual(self.r.state.last_guidance["outcome"], commands.PLAN_UPDATED)
        self.assertEqual(self.r.search_plan.get_next_cell(), (1, 2))
        self.r.search_plan.complete_current_cell()
        self.assertEqual(self.r.search_plan.get_next_cell(), (0, 2))
        # Same area again: nothing new to exclude
        self.dispatch("exclude_area", {"location": [0, 0], "radius": 10}, 2)
        self.assertEqual(self.r.state.last_guidance["outcome"], commands.NO_CHANGE)

    def test_exclude_cell_drops_an_active_target_and_preserves_other_priorities(self):
        self.assertEqual(self.r.search_plan.get_next_cell(), (0, 0))
        self.r.search_plan.prioritize_cell((1, 2))

        self.dispatch("exclude_cell", {"cell": [0, 0]})

        self.assertEqual(self.r.search_plan.excluded_cells, {(0, 0)})
        self.assertIsNone(self.r.search_plan.current_cell)
        self.assertEqual(self.r.search_plan.prioritized_cells, [[1, 2]])
        self.assertEqual(self.r.search_plan.get_next_cell(), (1, 2))
        self.assertEqual(self.r.state.last_guidance["outcome"], commands.PLAN_UPDATED)

    def test_direction_modifier_is_still_recorded_only(self):
        self.dispatch("suggest_direction", {"heading": 90})
        self.assertEqual(self.r.state.last_guidance["outcome"], commands.NO_CHANGE)
        self.assertEqual(self.r.search_plan.excluded_cells, set())

    def test_modifier_rejected_before_start(self):
        self.r.state.mission_state = MissionState.READY
        resp = self.client.post("/command", json={
            "type": "exclude_area", "params": {"location": [0, 0], "radius": 5}})
        self.assertEqual(resp.status_code, 409)

    def test_modifier_cannot_overwrite_a_pending_interrupt(self):
        resp = self.client.post("/command", json={
            "type": "investigate", "params": {"location": [0, 0], "radius": 10, "timebox": 60}})
        self.assertEqual(resp.status_code, 200)
        pending = self.r.pending_command
        resp = self.client.post("/command", json={
            "type": "suggest_direction", "params": {"heading": 45}})
        self.assertEqual(resp.status_code, 409)
        self.assertIs(self.r.pending_command, pending)

    def test_invalid_modifier_params_return_400(self):
        for kind, params in (("exclude_area", {"location": [0], "radius": 5}),
                             ("exclude_cell", {"cell": [0, -1]}),
                             ("prioritize_area", {"location": [0, 0], "radius": 0}),
                             ("suggest_direction", {"heading": 360})):
            resp = self.client.post("/command", json={"type": kind, "params": params})
            self.assertEqual(resp.status_code, 400, kind)


if __name__ == "__main__":
    unittest.main()
