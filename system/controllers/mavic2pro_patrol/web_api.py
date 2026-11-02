"""Contains anything relating to the operator control interface. This handles serving the UI, as well as being the REST API interface for interacting with the Mavic object"""


from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
from drone import Mavic

# Flask
app = Flask(__name__)
CORS(app) 

robot: None | Mavic = None

def get_robot() -> Mavic:
    if robot is None:
        raise RuntimeError("Robot not initialized")
    return robot

def init(robot_instance):
    global robot
    robot = robot_instance

# serving webUI control plane handler
@app.route("/", methods=["GET"])
def handle_ui():
    """Returns the web UI in ~/system/index.html"""
    return render_template('index.html')

@app.route("/state", methods=["GET"])
def get_state():
    """Return the current drone state as JSON."""
    return jsonify(get_robot().state.to_dict())

@app.route("/command", methods=["POST"])
def post_command():
    """Accept a command from the operator interface."""
    command = request.json
    robot.pending_command = command
    robot.state.last_command_id += 1 # Bumps counter as acknowledgment 
    return jsonify({"status": "accepted", "command_id": robot.state.last_command_id})

@app.route("/coverage", methods=["GET"])
def get_coverage():
    """Send the coverage grid to the UI."""
    r = get_robot()
    x, y, _ = r.state.position
    data = r.coverage.to_dict()
    data["nearest_unseen"] = r.coverage.nearest_unseen(x, y)
    return jsonify(data)


def run_server():
    app.run(host="localhost", port=5000, debug=False, use_reloader=False)

