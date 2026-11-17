import sys, types, json, math, os
from pathlib import Path
sys.path.insert(0, os.environ["DRONEX_SOURCE"])
import controller
controller.Robot = controller.Supervisor
from drone_characteristics import DEFAULT_SPEED, DEFAULT_FOV
config = types.ModuleType("mission_config")
class MissionConfig:
    def __init__(self):
        self.data = {"drone": {"speed_mps": float(os.environ.get("DRONEX_LOW_SPEED", "0.5")), "camera_fov_degrees": 30}}
    def to_dict(self):
        return self.data
config.MissionConfig = MissionConfig
sys.modules["mission_config"] = config
mapping = types.ModuleType("map_coordinates")
mapping.get_map_coordinates = lambda: None
sys.modules["map_coordinates"] = mapping
errors = types.ModuleType("pyproj.exceptions")
errors.ProjError = ValueError
sys.modules["pyproj.exceptions"] = errors
detection = types.ModuleType("person_detection")
class PersonDetector:
    def __init__(self, *args):
        pass
    def update(self, *args):
        pass
detection.PersonDetector = PersonDetector
sys.modules["person_detection"] = detection
from drone import Mavic
from drone_state import MissionState
robot = Mavic()
robot.state.mission_state = MissionState.SEARCHING
samples = []
class ProbeTask:
    name = "probe"
    def step(self, drone):
        now = drone.getTime()
        if now > 35:
            drone.mission.data["drone"] = {"speed_mps": float(os.environ.get("DRONEX_HIGH_SPEED", "2.0")), "camera_fov_degrees": 80}
        if 20 < now < 30 or 55 < now < 65:
            samples.append({"t": now, "x": drone.state.position[0], "y": drone.state.position[1], "speed": drone.gps.getSpeed(), "velocity": list(drone.gps.getSpeedVector()), "yaw": drone.current_pose[5], "altitude": drone.state.altitude, "fov": math.degrees(drone.camera.getFov())})
        if now > 66:
            low = [s for s in samples if s["t"] < 35]
            high = [s for s in samples if s["t"] > 35]
            result = {"low_samples": len(low), "high_samples": len(high), "low_mean_speed": sum(math.hypot(*s["velocity"][:2]) for s in low)/len(low), "high_mean_speed": sum(math.hypot(*s["velocity"][:2]) for s in high)/len(high), "low_fov": low[-1]["fov"], "high_fov": high[-1]["fov"]}
            Path(os.environ["DRONEX_PROBE_RESULT"]).write_text(json.dumps(result))
            Path(os.environ["DRONEX_PROBE_RESULT"]).with_suffix(".samples.json").write_text(json.dumps(samples))
            print("DRONEX_PROBE", json.dumps(result), flush=True)
            drone.simulationQuit(0)
        return (*drone.steer_toward([150, 0])[:2], False)
robot.current_task = ProbeTask()
robot.run()
