"""Run the real steering/camera code in a flat Webots fixture, without RF-DETR.

Usage: python tests/run_webots_characteristics_probe.py --webots /path/to/webots
Webots' configured Python interpreter needs numpy and flask. The Mavic2Pro
R2025a PROTO must be cached or downloadable. This is a component physics probe,
not a full mission, projected-map, detector or operator-interface demonstration.
"""
import argparse
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--webots", required=True)
    parser.add_argument("--port", default="1237")
    parser.add_argument("--low-speed", default="0.5")
    parser.add_argument("--high-speed", default="2")
    args = parser.parse_args()
    tests = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="dronex-characteristics-") as temporary:
        project = Path(temporary)
        controller = project / "controllers" / "characteristics_probe"
        controller.mkdir(parents=True)
        (project / "worlds").mkdir()
        shutil.copyfile(tests / "webots" / "characteristics_probe.py", controller / "characteristics_probe.py")
        world = project / "worlds" / "characteristics.wbt"
        shutil.copyfile(tests / "webots" / "characteristics.wbt", world)
        result_path = project / "result.json"
        environment = dict(os.environ, DRONEX_SOURCE=str(tests.parent / "system/controllers/mavic2pro_patrol"),
                           DRONEX_PROBE_RESULT=str(result_path), DRONEX_LOW_SPEED=args.low_speed, DRONEX_HIGH_SPEED=args.high_speed)
        subprocess.run([args.webots, "--batch", "--mode=fast", "--stdout", "--stderr",
                        "--no-rendering", "--port=" + args.port, str(world)],
                       env=environment, check=True, timeout=120)
        result = json.loads(result_path.read_text())
        print(json.dumps(result, indent=2))
        assert math.isclose(result["low_fov"], 30, abs_tol=1e-5)
        assert math.isclose(result["high_fov"], 80, abs_tol=1e-5)
        if float(args.high_speed) != float(args.low_speed):
            assert result["high_mean_speed"] > result["low_mean_speed"] * 1.3, "Speed settings had no measurable effect"
        else:
            print("Equal settings: testing startup and sustained flight at one speed.")
        print("Component probe passed. Target-speed accuracy and the complete project workflow still require validation.")

if __name__ == "__main__":
    main()
