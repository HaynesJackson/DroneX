"""Mission log for #103.
Saves what happened during the mission so it can be shown after."""


class MissionLog:
    # Keeps the drone's path and the important things that happened

    def __init__(self):
        self.path = []        # places the drone flew, like [[0, 2], [5, 3], ...]
        self.events = []      # things that happened, like "going home: low battery"
        self.last_save = 0    # time we last saved a point

    def add_point(self, x, y, time):
        # save where the drone is every 2 seconds
        if time - self.last_save >= 2:
            self.path.append([round(x, 1), round(y, 1)])
            self.last_save = time

    def add_event(self, time, text):
        # save something important and when it happened
        self.events.append({"time": round(time), "event": text})

    def to_dict(self, state, coverage):
        # everything the results page needs
        return {
            "end_reason": state.end_reason,
            "person_found": state.end_reason == "person found",
            "coverage_percent": coverage.coverage_percent(),
            "path": self.path,
            "events": self.events,
        }