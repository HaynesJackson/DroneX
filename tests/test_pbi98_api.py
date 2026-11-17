"""Real mission routes: round-trip and atomic rejection, with deterministic terrain fixtures."""
import copy
import importlib
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace, ModuleType
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"))
from drone_state import DroneState, MissionState

# These are route contract tests. Projection and terrain generation are separate
# dependencies and are replaced by deterministic fixtures, not simulated physics.
probability_stub = ModuleType("probability_map")
probability_stub.GRID_PATH = "fixture-grid"
probability_stub.load_grid = lambda path: {}
probability_stub.build_from_mission = lambda mission: {}
mapping_stub = ModuleType("map_coordinates")
mapping_stub.map_geometry = lambda grid: {}
mapping_stub.get_map_coordinates = lambda: None
projection_errors = ModuleType("pyproj.exceptions")
projection_errors.ProjError = type("FixtureProjectionError", (Exception,), {})
drone_stub = ModuleType("drone")
drone_stub.Mavic = object
controller_path = Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"
model_spec = importlib.util.spec_from_file_location("pbi98_mission_model", controller_path / "mission_config.py")
model = importlib.util.module_from_spec(model_spec)
with patch.dict(sys.modules, {"probability_map": probability_stub}):
    model_spec.loader.exec_module(model)
MissionConfig = model.MissionConfig
route_spec = importlib.util.spec_from_file_location("pbi98_routes", controller_path / "web_api.py")
api = importlib.util.module_from_spec(route_spec)
sys.modules["pbi98_routes"] = api
with patch.dict(sys.modules, {
    "drone": drone_stub, "mission_config": model, "probability_map": probability_stub,
    "map_coordinates": mapping_stub, "pyproj.exceptions": projection_errors
}):
    route_spec.loader.exec_module(api)

class MissionAPI(unittest.TestCase):
    def setUp(self):
        self.robot = SimpleNamespace(state=DroneState(), mission=MissionConfig(), pending_command=None,
            camera_fov_limits=(math.radians(20), math.radians(90)))
        api.init(self.robot)
        self.client = api.app.test_client()
        for target, name, value in (
            (model, "search_area_bounds", (-100, 100, -100, 100)),
            (api, "build_from_mission", {"cell_waypoints": [[[37, -119]]], "cell_waypoints_local": [[[0, 0]]], "cells": [[1]]}),
            (api, "make_search_area", dict(x_min=-20, y_min=-20, width=40, height=40))):
            patcher = patch.object(target, name, side_effect=lambda *args, result=value: copy.deepcopy(result))
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_round_trip_legacy_defaults_and_custom_settings(self):
        for incoming in ({}, {"drone": {"speed_mps": 0.5, "camera_fov_degrees": 30}},
                         {"drone": {"speed_mps": 2, "camera_fov_degrees": 80}}):
            self.assertEqual(self.client.post("/mission", json=incoming).status_code, 200)
            actual = self.client.get("/mission").json["mission"]
            self.assertEqual(actual["drone"]["speed_mps"], incoming.get("drone", {}).get("speed_mps", 0.5))
            self.assertEqual(actual["drone"]["camera_fov_degrees"], incoming.get("drone", {}).get("camera_fov_degrees", 45))
            self.assertEqual(self.robot.state.mission_state, MissionState.READY)

    def test_invalid_config_and_map_errors_leave_all_accepted_state_unchanged(self):
        self.client.post("/mission", json={"drone": {"speed_mps": 2}})
        previous = self.robot.mission
        coverage = self.robot.coverage
        grid = self.robot.probability_grid
        for incoming in ({"drone": {"speed_mps": "fast"}}, {"drone": {"camera_fov_degrees": 180}}):
            self.assertEqual(self.client.post("/mission", json=incoming).status_code, 400)
            self.assertIs(self.robot.mission, previous)
        for error, status in ((ValueError("LKP in water"), 400), (FileNotFoundError(), 503)):
            with patch.object(api, "build_from_mission", side_effect=error):
                self.assertEqual(self.client.post("/mission", json={}).status_code, status)
            self.assertIs(self.robot.mission, previous)
            self.assertIs(self.robot.coverage, coverage)
            self.assertIs(self.robot.probability_grid, grid)
            self.assertEqual(self.robot.state.mission_state, MissionState.READY)

    def test_world_camera_limits_and_active_mission_reject_without_change(self):
        self.robot.camera_fov_limits = (math.radians(45), math.radians(45))
        reply = self.client.post("/mission", json={"drone": {"camera_fov_degrees": 80}})
        self.assertEqual(reply.status_code, 400)
        self.assertEqual(reply.json["errors"][0]["field"], "drone.camera_fov_degrees")
        self.robot.state.mission_state = MissionState.SEARCHING
        self.assertEqual(self.client.post("/mission", json={}).status_code, 409)
