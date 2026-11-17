"""Exercise the real state endpoint and geographic converter without Webots."""
import importlib
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"))
from drone_state import DroneState
from map_coordinates import MapCoordinates
stub = ModuleType("drone")
stub.Mavic = object
with patch.dict(sys.modules, {"drone": stub}):
    api = importlib.import_module("web_api")

REFERENCE = dict(world_origin_latitude=37.835788, world_origin_longitude=-119.4911545,
                 world_origin_altitude=43.107821888255835, gps_coordinate_system="WGS84",
                 world_axes="ENU", crs="EPSG:32611")

class LiveMonitoring(unittest.TestCase):
    def setUp(self):
        self.state = DroneState()
        api.init(SimpleNamespace(state=self.state))
        self.client = api.app.test_client()
        self.coordinates = MapCoordinates(REFERENCE)

    def test_real_conversion_round_trip_preserves_local_position(self):
        self.state.position_valid = True
        for xy in ([0, 0], [-45, 15], [100, -80]):
            self.state.position = [*xy, 53]
            with patch.object(api, "get_map_coordinates", return_value=self.coordinates):
                reply = self.client.get("/state")
            self.assertEqual(reply.json["position"], [*xy, 53])
            converted = reply.json["position_wgs84"]
            actual = self.coordinates.to_local(*converted)
            for expected, value in zip(xy, actual):
                self.assertAlmostEqual(value, expected, places=6)
            self.assertEqual(reply.headers["Cache-Control"], "no-store")

    def test_initial_missing_invalid_and_recovered_coordinates(self):
        self.assertIsNone(self.client.get("/state").json["position_wgs84"])
        self.state.position_valid = True
        for exception in (FileNotFoundError(), ValueError(), KeyError("map_reference")):
            with patch.object(api, "get_map_coordinates", side_effect=exception):
                self.assertIsNone(self.client.get("/state").json["position_wgs84"])
        for point in ([float("nan"), 0, 1], [True, 0, 1], None, [1, 2]):
            self.state.position = point
            self.assertIsNone(self.client.get("/state").json["position_wgs84"])
        self.state.position = [0, 0, 53]
        with patch.object(api, "get_map_coordinates", return_value=self.coordinates):
            recovered = self.client.get("/state").json["position_wgs84"]
            self.assertAlmostEqual(recovered[0], REFERENCE["world_origin_latitude"], places=10)
            self.assertAlmostEqual(recovered[1], REFERENCE["world_origin_longitude"], places=10)
