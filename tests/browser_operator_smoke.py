"""Real browser/Alpine regression with deterministic HTTP fixtures.

This tests rendered controls and persistence, not Webots or RF-DETR.
Requires project dependencies plus playwright and an installed Chromium browser.
"""
import argparse
import base64
import copy
import json
from pathlib import Path
import sys
import tempfile
import threading
from urllib.parse import urlparse
from urllib.request import urlopen
from flask import Flask, render_template
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect

CONTROLLER = Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"
sys.path.insert(0, str(CONTROLLER))
from mission_config import DEFAULTS, merge_with_defaults
from map_coordinates import MapCoordinates

REFERENCE = dict(world_origin_latitude=37.835788, world_origin_longitude=-119.4911545,
                 world_origin_altitude=43.107821888255835, gps_coordinate_system="WGS84",
                 world_axes="ENU", crs="EPSG:32611")
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aT0YAAAAASUVORK5CYII=")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable", required=True)
    args = parser.parse_args()
    app = Flask(__name__, template_folder=str(CONTROLLER / "templates"), static_folder=str(CONTROLLER / "static"))
    app.add_url_rule("/", view_func=lambda: render_template("index.html"))
    server = make_server("127.0.0.1", 0, app)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = "http://127.0.0.1:" + str(server.server_port)
    coordinates = MapCoordinates(REFERENCE)
    state = dict(mission_state="idle", sim_tick=0, paused=False, mission=copy.deepcopy(DEFAULTS),
                 detection_pending=False, detection_id=0, last_guidance=None, command_id=0)
    posts, errors, checks = [], [], []
    assets = {}
    def route_request(route):
        request = route.request
        path = urlparse(request.url).path
        if request.resource_type == "image":
            return route.fulfill(status=200, content_type="image/png", body=PNG)
        if not request.url.startswith(base):
            if request.resource_type in ("script", "stylesheet"):
                if request.url not in assets:
                    with urlopen(request.url, timeout=30) as response:
                        assets[request.url] = response.read()
                return route.fulfill(status=200, body=assets[request.url], content_type="text/css" if request.resource_type == "stylesheet" else "application/javascript")
            return route.abort()
        if path == "/" or path.startswith("/static/"):
            return route.continue_()
        if request.method == "POST":
            payload = request.post_data_json
            posts.append((path, payload))
            if path == "/mission":
                state["mission"], _ = merge_with_defaults(payload)
                state["mission_state"] = "ready"
                data = dict(status="accepted", mission_state="ready")
            elif path == "/mission/start":
                state["mission_state"] = "searching"
                data = dict(status="accepted", start_pending=True)
            elif path == "/command":
                state["command_id"] += 1
                kind = payload["type"]
                if kind == "investigate":
                    state["mission_state"] = "investigating"
                else:
                    state["detection_pending"] = False
                    state["mission_state"] = "found" if kind == "confirm_detection" else "searching"
                state["last_guidance"] = dict(command_id=state["command_id"], type=kind,
                    status="processed", outcome="plan_updated", message="Fixture controller processed command")
                data = dict(status="accepted", command_id=state["command_id"])
            else:
                data = dict(status="accepted")
        elif path == "/state":
            if not state["paused"]:
                state["sim_tick"] += 1
            x = state["sim_tick"] * 0.25
            data = dict(sim_tick=state["sim_tick"], position=[x, 0, 10], position_valid=True,
                position_wgs84=coordinates.to_latlon(x, 0), mission_state=state["mission_state"],
                current_task="investigate" if state["mission_state"] == "investigating" else "patrol",
                destination=[100, 0], detection_pending=state["detection_pending"],
                detection_id=state["detection_id"], detection_location=[x, 0, 10],
                detection_confidence=0.95, last_guidance=state["last_guidance"])
        elif path == "/mission":
            data = dict(mission_state=state["mission_state"], mission=state["mission"], defaults=DEFAULTS, start_pending=False)
        elif path == "/coverage":
            data = dict(coverage_percent=min(75, state["sim_tick"]))
        elif path == "/map_geometry":
            data = dict(terrain_outline=coordinates.outline(dict(x_min=-100,x_max=100,y_min=-100,y_max=100)))
        elif path == "/camera/settings":
            data = dict(fps=5, enabled=True)
        else:
            return route.fulfill(status=404, json={})
        return route.fulfill(status=202 if path == "/mission/start" and request.method == "POST" else 200, json=data)

    def setup(context):
        context.route("**/*", route_request)
        context.on("page", lambda page: page.on("pageerror", lambda error: errors.append(str(error))))
        for existing in context.pages:
            existing.on("pageerror", lambda error: errors.append(str(error)))
        return context.pages[0] if context.pages else context.new_page()

    with tempfile.TemporaryDirectory(prefix="dronex-browser-") as temporary, sync_playwright() as playwright:
        profile = str(Path(temporary) / "profile")
        context = playwright.chromium.launch_persistent_context(profile, executable_path=args.browser_executable, headless=True)
        page = setup(context)
        page.goto(base, wait_until="domcontentloaded")
        expect(page.get_by_text("Connected", exact=True)).to_be_visible(timeout=15000)
        def field(model):
            return page.locator('[x-model="' + model + '"]')
        field("form.last_known_position_x").fill("-45")
        field("form.last_known_position_y").fill("15")
        field("form.minutes_since_seen").fill("12")
        field("form.person.age_group").select_option("adult")
        field("form.person.notes").fill("Blue coat")
        field("form.weather.current").select_option("fog")
        field("form.drone.speed_mps").fill("2")
        field("form.drone.camera_fov_degrees").fill("80")
        page.get_by_label("Scenario name", exact=True).fill("Browser scenario")
        before = len(posts)
        page.get_by_role("button", name="Save Scenario", exact=True).click()
        expect(page.get_by_text("Scenario saved. Current mission unchanged.", exact=True)).to_be_visible()
        assert len(posts) == before
        page.reload(wait_until="domcontentloaded")
        expect(page.get_by_text("Connected", exact=True)).to_be_visible(timeout=15000)
        page.get_by_label("Saved scenarios", exact=True).select_option("Browser scenario")
        page.get_by_role("button", name="Load Scenario", exact=True).click()
        expect(field("form.person.notes")).to_have_value("Blue coat")
        expect(field("form.drone.detection_range")).to_have_value("20")
        expect(field("form.weather.since_disappearance")).to_have_value("clear")
        expect(field("form.drone.camera_fov_degrees")).to_have_value("80")
        assert len(posts) == before
        checks.append("save/refresh/load with explicit defaults and no POST")
        context.close()
        context = playwright.chromium.launch_persistent_context(profile, executable_path=args.browser_executable, headless=True)
        page = setup(context)
        page.goto(base, wait_until="domcontentloaded")
        expect(page.get_by_text("Connected", exact=True)).to_be_visible(timeout=15000)
        page.get_by_label("Saved scenarios", exact=True).select_option("Browser scenario")
        page.get_by_role("button", name="Load Scenario", exact=True).click()
        field("form.drone.speed_mps").fill("1.5")
        page.get_by_role("button", name="Submit Mission", exact=True).click()
        expect(page.locator('[data-testid="pbi67-start"]')).to_be_enabled()
        assert state["mission"]["drone"]["speed_mps"] == 1.5
        assert state["mission"]["drone"]["camera_fov_degrees"] == 80
        checks.append("persistent browser reopen, edit and explicit submit")
        page.locator('[data-testid="pbi67-start"]').click()
        expect(page.get_by_text("Connected", exact=True)).to_be_visible()
        page.get_by_role("button", name="Mission / Guidance", exact=True).click()
        page.get_by_label("Location X (m)", exact=True).fill("-45")
        page.get_by_label("Location Y (m)", exact=True).fill("15")
        page.get_by_role("button", name="Send Investigate", exact=True).click()
        expect(page.get_by_role("button", name="Send Investigate", exact=True)).to_be_disabled()
        assert [payload["type"] for path,payload in posts if path == "/command"] == ["investigate"]
        checks.append("real Start/investigate clicks and second-interrupt disabled")
        state["mission_state"] = "searching"
        state["detection_pending"] = True
        state["detection_id"] = 1
        expect(page.get_by_role("button", name="Confirm", exact=True)).to_be_enabled(timeout=10000)
        page.get_by_role("button", name="Confirm", exact=True).click()
        expect(page.get_by_text("Person confirmed. Awaiting mission completion.", exact=True).first).to_be_visible(timeout=10000)
        state["mission_state"] = "searching"
        state["detection_pending"] = True
        state["detection_id"] = 2
        expect(page.get_by_role("button", name="Reject", exact=True)).to_be_enabled(timeout=10000)
        page.get_by_role("button", name="Reject", exact=True).click()
        expect(page.get_by_role("button", name="Reject", exact=True)).to_have_count(0)
        checks.append("nested Alpine Confirm/Reject clicks with searching + pending detection")
        marker = page.locator('path[fill="#dc2626"]')
        expect(marker).to_have_count(1)
        before_d = marker.get_attribute("d")
        expect(marker).not_to_have_attribute("d", before_d, timeout=10000)
        state["paused"] = True
        expect(page.get_by_text("Disconnected / Stalled", exact=True)).to_be_visible(timeout=10000)
        expect(marker).to_have_count(0)
        state["paused"] = False
        expect(page.get_by_text("Connected", exact=True)).to_be_visible(timeout=10000)
        expect(marker).to_have_count(1)
        checks.append("real Leaflet movement, heartbeat pause/removal and recovery")
        page.get_by_role("button", name="Mission Config", exact=True).click()
        page.evaluate("""() => {
            const key='dronex.scenarios.v1';
            const data=JSON.parse(localStorage.getItem(key));
            data.scenarios.push({name:'Broken',mission:{}});
            localStorage.setItem(key,JSON.stringify(data));
        }""")
        page.reload(wait_until="domcontentloaded")
        expect(page.get_by_text("Some saved scenarios are invalid or outdated and cannot be loaded.", exact=True)).to_be_visible()
        assert page.locator('#savedScenario option').all_text_contents() == ["Select a scenario","Browser scenario"]
        checks.append("corrupt record warning preserves valid saved scenario")
        assert not errors, errors
        checks.append("no JavaScript/Alpine page errors")
        context.close()
    server.shutdown()
    print(json.dumps(dict(checks=checks, posts=posts, page_errors=errors), indent=2))

if __name__ == "__main__":
    main()
