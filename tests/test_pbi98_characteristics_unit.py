"""Pure validation and device-adapter tests, independent of heavy simulation dependencies."""
import importlib.util
import math
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch
CONTROLLER = Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"
sys.path.insert(0, str(CONTROLLER))
from drone_characteristics import apply_camera_fov, limit_forward_pitch
probability_stub = ModuleType("probability_map")
probability_stub.GRID_PATH = "test-grid"
probability_stub.load_grid = lambda path: dict(origin_x=-200, origin_y=-200, num_rows=40, num_cols=40, cell_size=10)
spec = importlib.util.spec_from_file_location("characteristics_mission_config", CONTROLLER / "mission_config.py")
config = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {"probability_map": probability_stub}):
    spec.loader.exec_module(config)

class Characteristics(unittest.TestCase):
    def test_defaults_legacy_missions_and_two_valid_settings(self):
        mission = config.MissionConfig()
        self.assertEqual(mission.submit({}), [])
        self.assertEqual(mission.to_dict()["drone"]["speed_mps"], 0.5)
        self.assertEqual(mission.to_dict()["drone"]["camera_fov_degrees"], 45)
        for speed, fov in ((0.5, 20), (3, 90)):
            self.assertEqual(mission.submit({"drone": {"speed_mps": speed, "camera_fov_degrees": fov}}), [])
            self.assertEqual(mission.to_dict()["drone"]["speed_mps"], speed)
            self.assertEqual(mission.to_dict()["drone"]["camera_fov_degrees"], fov)
            self.assertEqual(mission.to_dict()["drone"]["max_flight_minutes"], 30)

    def test_invalid_fields_preserve_previously_accepted_values(self):
        mission = config.MissionConfig()
        mission.submit({"drone": {"speed_mps": 2, "camera_fov_degrees": 60}})
        previous = mission.to_dict()
        for field, values in {
            "speed_mps": [0, -1, 0.49, 3.01, "2", True, None, float("nan"), float("inf")],
            "camera_fov_degrees": [0, 19.9, 90.1, "60", False, None, float("nan"), float("inf")]
        }.items():
            for value in values:
                errors = mission.submit({"drone": {field: value}})
                self.assertIn("drone." + field, [error["field"] for error in errors])
                self.assertEqual(mission.to_dict(), previous)

    def test_speed_changes_effort_in_existing_controller_units(self):
        self.assertGreater(limit_forward_pitch(-1, 0.8, 0.5), limit_forward_pitch(-1, 0.8, 2))
        self.assertEqual(limit_forward_pitch(-1, 0, 0.5), -1)
        self.assertEqual(limit_forward_pitch(0.05, 2, 0.5), 0.05)
        self.assertEqual(limit_forward_pitch(-1, 4, 1), 1.0)

    def test_high_speed_startup_retains_stable_initial_effort(self):
        # Regression: an aligned 3 m/s start previously applied -6 from hover
        # and overturned the real drone before reaching a straight-flight sample.
        for target in (1, 2, 3):
            self.assertEqual(limit_forward_pitch(-1, 0, target), -1)
        self.assertGreater(limit_forward_pitch(-1, .5, 3),
                           limit_forward_pitch(-1, 2.5, 3))
        self.assertEqual(limit_forward_pitch(-1, 3, 3), -6)

    def test_two_fovs_call_real_camera_api_in_radians(self):
        camera = Mock()
        camera.getMinFov.return_value = math.radians(20)
        camera.getMaxFov.return_value = math.radians(90)
        current = math.radians(45)
        camera.getFov.side_effect = lambda: current
        def set_fov(value):
            nonlocal current
            current = value
        camera.setFov.side_effect = set_fov
        for degrees in (30, 80):
            apply_camera_fov(camera, degrees)
            self.assertAlmostEqual(camera.setFov.call_args.args[0], math.radians(degrees))
            self.assertAlmostEqual(current, math.radians(degrees))
        with self.assertRaises(ValueError):
            apply_camera_fov(camera, 100)

    def test_unsupported_or_ignored_fov_is_an_error(self):
        camera = Mock()
        camera.getMinFov.return_value = camera.getMaxFov.return_value = math.radians(45)
        camera.getFov.return_value = math.radians(45)
        apply_camera_fov(camera, 45)
        camera.setFov.assert_not_called()
        with self.assertRaises(ValueError):
            apply_camera_fov(camera, 60)
        camera.getMaxFov.return_value = math.radians(90)
        with self.assertRaises(ValueError):
            apply_camera_fov(camera, 60)
