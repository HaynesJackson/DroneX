"""Mission log for #103.
Saves what happened during the mission so it can be shown after."""

from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock
from uuid import uuid4


class MissionLog:
    # Keeps the drone's path and the important things that happened

    def __init__(self, configuration=None, mission_name=""):
        self.run_id = uuid4().hex
        self.configuration = deepcopy(configuration)
        self.terminal = None
        self.mission_name = mission_name
        self.started_at = None
        self.completed_at = None
        self.archive_status = None
        self.archive_report = None
        self.archive_lock = Lock()
        self.confirmed_detection = None
        self.confirmed_jpeg = None
        self.elapsed_seconds = None
        self._started_at = None
        self.path = []        # places the drone flew, like [[0, 2], [5, 3], ...]
        self.events = []      # things that happened, like "going home: low battery"
        self.last_save = 0    # time we last saved a point

    def add_point(self, x, y, time):
        if self._started_at is not None:
            self.elapsed_seconds = max(0, time - self._started_at)
        # save where the drone is every 2 seconds
        if time - self.last_save >= 2:
            self.path.append([round(x, 1), round(y, 1)])
            self.last_save = time

    def add_event(self, time, text, **details):
        # save something important and when it happened
        if text == "mission started" and self._started_at is None:
            self._started_at = time
            self.started_at = datetime.now(timezone.utc).isoformat()
        self.events.append({"time": round(time), "simulation_time": float(time), "event": text, **details})

    def finish(self, robot, time):
        self.completed_at = datetime.now(timezone.utc).isoformat()
        if self._started_at is not None:
            self.elapsed_seconds = max(0, time - self._started_at)
        self.terminal = self.capture_report(robot)

    def capture_report(self, robot):
        plan = getattr(robot, "search_plan", None)
        grid = getattr(robot, "probability_grid", None) or {}
        configuration = self.configuration
        if configuration is None and hasattr(robot, "mission"):
            configuration = robot.mission.to_dict()
        return deepcopy({
            **self.to_dict(robot.state, robot.coverage),
            "configuration": configuration,
            "confirmed_detection": self.confirmed_detection,
            "local_locations": {
                "takeoff": getattr(robot, "home", None),
                "detection": getattr(robot.state, "detection_location", None),
            },
            "probabilities": grid.get("probabilities"),
            "prioritized_cells": list(getattr(plan, "prioritized_cells", ())),
            "excluded_cells": sorted(getattr(plan, "excluded_cells", ())),
            "blocked_cells": sorted(getattr(plan, "blocked_cells", ())),
            "completed_cells": sorted(plan.completed_cells) if plan is not None else None,
            "search_complete": getattr(plan, "search_complete", None),
            "search_exhausted": getattr(plan, "exhausted", None),
        })

    def to_dict(self, state, coverage):
        # everything the results page needs
        return {
            "end_reason": state.end_reason,
            "person_found": state.end_reason == "person found",
            "coverage_percent": coverage.coverage_percent(),
            "path": self.path,
            "events": self.events,
        }
