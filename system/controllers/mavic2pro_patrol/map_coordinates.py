"""Keep the Webots positions and the positions on the UI map lined up."""

import json
import math
from functools import lru_cache
from pathlib import Path

from pyproj import Transformer


TERRAIN_GRID_PATH = Path(__file__).resolve().parents[1] / "map_supervisor/terrain_grid.json"


class MapCoordinates:
    def __init__(self, reference):
        if not isinstance(reference, dict):
            raise ValueError("Map reference must be a JSON object")
        latitude = reference["world_origin_latitude"]
        longitude = reference["world_origin_longitude"]
        altitude = reference["world_origin_altitude"]
        if not all(isinstance(value, (int, float)) and not isinstance(value, bool)
                   and math.isfinite(value) for value in (latitude, longitude, altitude)):
            raise ValueError("Map origin must contain numeric latitude, longitude, and altitude")
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
            raise ValueError("Map origin latitude or longitude is outside its range")
        if reference["gps_coordinate_system"] != "WGS84" or reference["world_axes"] != "ENU":
            raise ValueError("The geographic map needs WGS84 GPS and ENU world axes")

        self.origin_altitude = altitude
        self.to_projected_map = Transformer.from_crs(
            "EPSG:4326", reference["crs"], always_xy=True
        )
        self.to_geographic_map = Transformer.from_crs(
            reference["crs"], "EPSG:4326", always_xy=True
        )
        self.origin_easting, self.origin_northing = self.to_projected_map.transform(
            longitude, latitude, errcheck=True
        )

    def to_latlon(self, world_x, world_y):
        # Webots starts at zero. Add the map offset before converting the position.
        longitude, latitude = self.to_geographic_map.transform(
            self.origin_easting + world_x,
            self.origin_northing + world_y,
            errcheck=True,
        )
        return [latitude, longitude]  # Leaflet needs latitude first.

    def to_local(self, latitude, longitude):
        easting, northing = self.to_projected_map.transform(
            longitude, latitude, errcheck=True
        )
        return [easting - self.origin_easting, northing - self.origin_northing]

    def outline(self, bounds):
        # Convert all four corners so the outline keeps the same shape on the UI.
        return [
            self.to_latlon(bounds["x_min"], bounds["y_min"]),
            self.to_latlon(bounds["x_max"], bounds["y_min"]),
            self.to_latlon(bounds["x_max"], bounds["y_max"]),
            self.to_latlon(bounds["x_min"], bounds["y_max"]),
        ]


def get_map_coordinates():
    # The supervisor reads the live world's GPS reference and puts it in this file.
    last_changed = TERRAIN_GRID_PATH.stat().st_mtime_ns
    return _coordinates_from_grid(last_changed)


@lru_cache(maxsize=1)
def _coordinates_from_grid(last_changed):
    # Reuse the converter until the supervisor writes an updated map.
    with TERRAIN_GRID_PATH.open(encoding="utf-8") as grid_file:
        return MapCoordinates(json.load(grid_file)["map_reference"])


def map_geometry(grid):
    coordinates = MapCoordinates(grid["map_reference"])
    return {
        "map_reference": grid["map_reference"],
        "cell_size": grid["cell_size"],
        "num_rows": grid["num_rows"],
        "num_cols": grid["num_cols"],
        "terrain_bounds": grid["terrain_bounds"],
        "search_bounds": grid["search_bounds"],
        "terrain_outline": coordinates.outline(grid["terrain_bounds"]),
    }
