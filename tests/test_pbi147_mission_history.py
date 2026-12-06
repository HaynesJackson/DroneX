"""Local report persistence with real Flask routes and a fixture Webots robot."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
import gzip
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import ModuleType, SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch
from urllib.parse import quote
import numpy  # Load before temporarily replacing Webots and detector imports.


CONTROLLER = Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"
sys.path.insert(0, str(CONTROLLER))

from coverage_grid import CoverageGrid
from drone_state import DroneState, MissionState
import mission_archive
from mission_config import MissionConfig

fake_drone = ModuleType("drone")
fake_drone.Mavic = object
with patch.dict(sys.modules, {"drone": fake_drone}):
    web_api = importlib.import_module("web_api")

fake_controller = ModuleType("controller")
fake_controller.Robot = object
fake_detector = ModuleType("person_detection")
fake_detector.PersonDetector = object
with patch.dict(sys.modules, {"controller": fake_controller, "person_detection": fake_detector}):
    from drone import Mavic


GRID = {
    "origin_x": -20, "origin_y": -20, "cell_size": 10, "num_rows": 4, "num_cols": 4,
    "terrain_bounds": {"x_min": -20, "x_max": 20, "y_min": -20, "y_max": 20},
    "map_reference": {"world_origin_latitude": 37.835788, "world_origin_longitude": -119.4911545,
                      "world_origin_altitude": 2800, "gps_coordinate_system": "WGS84",
                      "world_axes": "ENU", "crs": "EPSG:32611"},
}
JPEG = b"\xff\xd8test-evidence\xff\xd9"


class MissionHistory(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {"DRONEX_MISSION_HISTORY_DIR": folder}))
        self.enterContext(patch.object(web_api, "load_grid", return_value=GRID))
        self.enterContext(patch("mission_config.load_grid", return_value=GRID))
        probabilities = [[0.25, 0.75, 0, 0], *([[0, 0, 0, 0]] * 3)]
        self.enterContext(patch.object(web_api, "build_from_mission", side_effect=lambda _: {
            "probabilities": probabilities, "cell_waypoints": [], "cell_waypoints_local": []
        }))
        self.addCleanup(web_api.init, web_api.robot)
        self.client = web_api.app.test_client()

    def new_robot(self):
        robot = SimpleNamespace(state=DroneState(), home=None, mission=MissionConfig())
        web_api.init(robot)
        return robot

    def configure(self, name="", coordinate=1):
        robot = self.new_robot()
        response = self.client.post("/mission", json={"last_known_position": [coordinate, 4]},
                                    headers={"X-DroneX-Mission-Name": quote(name)})
        self.assertEqual(response.status_code, 200, response.json)
        self.assertNotIn("mission_name", response.json["mission"])
        return robot

    def end(self, robot, reason="operator"):
        for name in ("front_left_motor", "front_right_motor", "rear_left_motor", "rear_right_motor"):
            setattr(robot, name, Mock())
        robot.end_reason = reason
        robot.state.mission_state = MissionState.FOUND if reason == "person found" else MissionState.SEARCHING
        robot.home = (3, 4)
        robot.getTime = lambda: 83.2
        robot.coverage = CoverageGrid(-20, -20, 40, 40)
        robot.coverage.update(2, 2, 10)
        robot.search_plan = SimpleNamespace(completed_cells={(0, 1)}, excluded_cells={(0, 2)},
                                            blocked_cells={(0, 3)}, prioritized_cells=[(0, 0)], current_cell=None)
        log = robot.mission_log
        log.add_event(62.7, "mission started")
        log.add_point(3.5, 4.5, 64)
        log.add_event(65.1, "Investigation accepted")
        if reason == "person found":
            robot.state.detection_location = [7, 8, 9]
            log.add_event(72.2, "Person confirmed")
            log.confirmed_detection = {"id": 2, "location": [7, 8, 9], "confidence": 0.9,
                                       "captured_at": 71.1, "confirmed_at": 72.2}
            log.confirmed_jpeg = JPEG

        def save_ended(current_log):
            self.assertIs(robot.state.mission_state, MissionState.ENDED)
            return web_api.archive_terminal(current_log)

        robot.archive_terminal = save_ended
        Mavic.end_mission(robot)
        return log.run_id

    def test_successful_report_retains_aligned_data_and_confirmed_evidence(self):
        robot = self.configure("Ridge trail \u2013 search")
        run = self.end(robot, "person found")
        report = self.client.get(f"/mission-history/{run}").json
        self.assertEqual(report["display_name"], "Ridge trail \u2013 search")
        self.assertTrue(report["person_found"])
        self.assertEqual(report["configuration"], robot.mission.to_dict())
        self.assertEqual(report["completed_cells"], [[0, 1]])
        self.assertEqual(report["excluded_cells"], [[0, 2]])
        self.assertEqual(report["blocked_cells"], [[0, 3]])
        self.assertEqual(report["prioritized_cells"], [[0, 0]])
        self.assertEqual(report["coverage_percent"], robot.coverage.coverage_percent())
        self.assertAlmostEqual(report["duration_seconds"], 20.5)
        self.assertLessEqual(datetime.fromisoformat(report["started_at"]), datetime.fromisoformat(report["completed_at"]))
        self.assertEqual(report["path"], [[3.5, 4.5]])
        self.assertNotEqual(report["path_wgs84"][0], report["mission_locations"]["takeoff"])
        self.assertEqual(report["mission_locations_local"]["detection"], [7, 8, 9])
        self.assertEqual(report["grid"]["cells"][1]["id"], "B1")
        self.assertEqual(report["probabilities"][0][1], 0.75)
        self.assertEqual([entry["event"] for entry in report["events"]],
                         ["mission started", "Investigation accepted", "Person confirmed", "mission ended: person found"])
        self.assertEqual(self.client.get(f"/mission-history/{run}/snapshot?id=2").data, JPEG)
        self.assertEqual(self.client.get(f"/mission-history/{run}/snapshot?id=6").status_code, 404)
        self.assertEqual(report["confirmed_detection"]["location"], [7, 8, 9])
        compressed = self.client.get(f"/mission-history/{run}", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(compressed.headers["Content-Encoding"], "gzip")
        self.assertEqual(json.loads(gzip.decompress(compressed.data)), report)
        current = self.client.get("/results").json
        self.assertNotIn("grid", current)
        self.assertEqual(current["path_wgs84"], report["path_wgs84"])

    def test_fresh_controller_and_duplicate_names_stay_isolated(self):
        first = self.end(self.configure("Trail", 1), "person found")
        second = self.end(self.configure("Trail", 2), "operator")
        third = self.end(self.configure("", 3), "low battery")
        current = self.new_robot()
        current.state.mission_state = MissionState.SEARCHING
        items = self.client.get("/mission-history").json["reports"]
        self.assertEqual([item["run_id"] for item in items], [third, second, first])
        self.assertEqual([item["display_name"] for item in items], ["Search mission", "Trail (2)", "Trail"])
        first_report = self.client.get(f"/mission-history/{first}").json
        second_report = self.client.get(f"/mission-history/{second}").json
        self.assertEqual(first_report["display_name"], "Trail")
        self.assertEqual(second_report["display_name"], "Trail (2)")
        self.assertEqual(second_report["mission_name"], "Trail")
        self.assertEqual(mission_archive.read_record(second)["report"]["display_name"], "Trail")
        self.assertTrue(first_report["person_found"])
        self.assertFalse(second_report["person_found"])
        self.assertEqual(second_report["end_reason"], "operator")
        self.assertEqual(first_report["configuration"]["last_known_position"], [1, 4])
        self.assertEqual(second_report["configuration"]["last_known_position"], [2, 4])
        self.assertNotIn("detection", second_report["mission_locations"])
        self.assertEqual(self.client.get(f"/mission-history/{second}/snapshot?id=2").status_code, 404)
        self.assertEqual(self.client.post(f"/mission-history/{first}/retry").status_code, 409)
        self.assertIs(current.state.mission_state, MissionState.SEARCHING)

    def test_storage_is_reopened_in_a_separate_python_process(self):
        robot = self.configure("Restart")
        run = self.end(robot, "person found")
        script = ("import sys, types; stub = types.ModuleType('drone'); stub.Mavic = object; "
                  "sys.modules['drone'] = stub; import web_api; "
                  "client = web_api.app.test_client(); run = sys.argv[1]; "
                  "print(web_api.controller_instance_id); "
                  "print(client.get('/mission-history/' + run).json['display_name']); "
                  "print(client.get('/mission-history/' + run + '/snapshot?id=2').data.hex())")
        output = subprocess.check_output([sys.executable, "-c", script, run], cwd=CONTROLLER, text=True)
        instance, name, evidence = output.splitlines()
        self.assertNotEqual(instance, web_api.controller_instance_id)
        self.assertEqual(name, "Restart")
        self.assertEqual(evidence, JPEG.hex())

    def test_failed_publication_can_retry_without_changing_frozen_payload(self):
        robot = self.configure("Retry")
        with patch.object(mission_archive, "publish_record", side_effect=PermissionError("fixture denied")):
            run = self.end(robot)
            self.assertEqual(robot.mission_log.archive_status, "failed")
            self.assertEqual(self.client.get(f"/mission-history/{run}").status_code, 404)
            self.assertEqual(self.client.post(f"/mission-history/{run}/retry").status_code, 503)
        self.assertEqual(list(mission_archive.archive_directory().iterdir()), [])
        expected = robot.mission_log.archive_report["path"][:]
        robot.mission_log.path.append([50, 60])
        self.assertEqual(self.client.post(f"/mission-history/{run}/retry").json["archive_status"], "saved")
        self.assertEqual(self.client.get(f"/mission-history/{run}").json["path"], expected)

    def test_concurrent_publication_and_retried_ended_report_are_idempotent(self):
        robot = self.configure()
        run = self.end(robot)
        log = robot.mission_log
        target = mission_archive.record_path(run)
        original = target.read_bytes()
        with ThreadPoolExecutor(max_workers=4) as executor:
            for future in [executor.submit(mission_archive.save_record, log.archive_report, None) for _ in range(8)]:
                future.result()
        for _ in range(3):
            self.assertEqual(self.client.get("/state").json["archive_status"], "saved")
            self.assertEqual(self.client.post(f"/mission-history/{run}/retry").status_code, 200)
        self.assertEqual(list(target.parent.iterdir()), [target])
        self.assertEqual(target.read_bytes(), original)

    def test_corrupt_record_is_reported_and_never_replaced(self):
        robot = self.configure()
        run = self.end(robot)
        path = mission_archive.record_path(run)
        path.write_text("{broken", encoding="utf-8")
        robot.mission_log.archive_status = "failed"
        self.assertEqual(self.client.get(f"/mission-history/{run}").status_code, 422)
        self.assertEqual(self.client.get("/mission-history").json, {"reports": [], "more": False, "skipped": 1})
        self.assertEqual(self.client.post(f"/mission-history/{run}/retry").status_code, 503)
        self.assertEqual(path.read_text(encoding="utf-8"), "{broken")
        self.assertEqual(self.client.get("/mission-history/not-a-run").status_code, 422)

    def test_corrupt_nested_records_never_hide_valid_or_partially_available_reports(self):
        run = self.end(self.configure(), "person found")
        source = mission_archive.read_record(run)
        mutations = (
            lambda item: item["report"]["grid"]["cells"][0].update(corners_wgs84=[[0, 0]]),
            lambda item: item["report"].update(coverage_percent=float("nan")),
            lambda item: item["report"].update(probabilities=[[0, 1]]),
            lambda item: item["report"]["configuration"]["drone"].update(speed_mps="fast"),
            lambda item: item.update(evidence="%%%malformed"),
            lambda item: item.update(evidence_sha256="wrong"),
            lambda item: item.update(version=100),
        )
        for index, mutate in enumerate(mutations, 1):
            record = deepcopy(source)
            damaged = f"{index:032x}"
            record["report"]["run_id"] = damaged
            mutate(record)
            path = mission_archive.record_path(damaged)
            raw = json.dumps(record)
            path.write_text(raw, encoding="utf-8")
            self.assertEqual(self.client.get(f"/mission-history/{damaged}").status_code, 422)
            self.assertEqual(path.read_text(encoding="utf-8"), raw)
        valid_partial = deepcopy(source["report"])
        partial_id = "f" * 32
        valid_partial.update(run_id=partial_id, started_at=None, coverage_percent=None, path_wgs84=None,
                             probabilities=None, completed_cells=None, confirmed_detection=None, evidence_available=False)
        mission_archive.save_record(valid_partial, None)
        listing = self.client.get("/mission-history").json
        self.assertEqual(listing["skipped"], len(mutations))
        self.assertEqual({entry["run_id"] for entry in listing["reports"]}, {partial_id, run})
        self.assertIsNone(self.client.get(f"/mission-history/{partial_id}").json["started_at"])

    def test_native_reload_is_admitted_once_for_the_durable_current_run(self):
        control_for = web_api.control_for
        robot = self.configure()
        run = self.end(robot)
        robot.spawn_emitter = Mock()
        request = {"run_id": run, "controller_instance_id": web_api.controller_instance_id}
        path = "/mission/reload"
        self.assertEqual(self.client.post(path, json=request, headers={"Origin": "https://remote.test"}).status_code, 403)
        robot.state.mission_state = MissionState.SEARCHING
        self.assertEqual(self.client.post(path, json=request).status_code, 409)
        robot.state.mission_state = MissionState.ENDED
        self.assertEqual(self.client.post(path, json={**request, "controller_instance_id": "stale"}).status_code, 409)
        robot.mission_log.archive_status = "failed"
        self.assertEqual(self.client.post(path, json=request).status_code, 409)
        robot.mission_log.archive_status = "saved"
        first = self.client.post(path, json=request)
        second = self.client.post(path, json=request)
        self.assertEqual(first.status_code, 202)
        self.assertEqual(second.json, first.json)
        control = control_for(robot)
        with control.lock:
            control.consume_reload(robot)
            control.consume_reload(robot)
        robot.spawn_emitter.send.assert_called_once()
        packet = json.loads(robot.spawn_emitter.send.call_args.args[0])
        self.assertEqual(packet, {"op": "dronex_reload_v1", "id": first.json["reload_id"], "run_id": run})

    def test_expired_or_missing_archive_never_reloads(self):
        robot = self.configure()
        run = self.end(robot)
        robot.spawn_emitter = Mock()
        request = {"run_id": run, "controller_instance_id": web_api.controller_instance_id}
        path = mission_archive.record_path(run)
        original = path.read_bytes()
        path.write_text("{broken", encoding="utf-8")
        rejected = self.client.post("/mission/reload", json=request)
        self.assertEqual(rejected.status_code, 409)
        self.assertEqual(rejected.json["archive_status"], "failed")
        self.assertEqual(robot.mission_log.archive_status, "failed")
        path.write_bytes(original)
        self.assertEqual(self.client.post(f"/mission-history/{run}/retry").status_code, 200)
        self.assertEqual(self.client.post("/mission/reload", json=request).status_code, 202)
        control = web_api.control_for(robot)
        with control.lock:
            control.reload_deadline = 0
            control.consume_reload(robot)
        robot.spawn_emitter.send.assert_not_called()

    def test_empty_and_paginated_history(self):
        self.assertEqual(self.client.get("/mission-history").json, {"reports": [], "more": False, "skipped": 0})
        run = self.end(self.configure())
        original = mission_archive.read_record(run)["report"]
        for day in range(1, 12):
            record = {**original, "run_id": f"{day:032x}", "display_name": "Search mission " + f"{day:032x}"[:8], "started_at": f"2020-01-{day:02d}T11:00:00+00:00",
                      "completed_at": f"2020-01-{day:02d}T12:00:00+00:00"}
            mission_archive.save_record(record, None)
        page = self.client.get("/mission-history").json
        self.assertEqual(len(page["reports"]), 10)
        self.assertEqual(page["reports"][0]["run_id"], run)
        self.assertEqual(page["reports"][0]["display_name"], "Search mission (12)")
        self.assertTrue(page["more"])
        rest = self.client.get("/mission-history", query_string={"before": page["reports"][-1]["run_id"]}).json
        self.assertEqual(len(rest["reports"]), 2)
        self.assertFalse(rest["more"])
        self.assertEqual(rest["reports"][-1]["run_id"], f"{1:032x}")
        self.assertEqual(rest["reports"][-1]["display_name"], "Search mission")
        self.assertEqual(self.client.get(f"/mission-history/{run}").json["display_name"], "Search mission (12)")

    def test_archived_endpoints_do_not_publish_cross_origin_report_access(self):
        client = self.client
        run = self.end(self.configure())
        origin = {"Origin": "https://example.test"}
        for endpoint in ("/mission-history", f"/mission-history/{run}", f"/mission-history/{run}/snapshot?id=2"):
            self.assertNotIn("Access-Control-Allow-Origin", client.get(endpoint, headers=origin).headers)
