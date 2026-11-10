"""Contains anything relating to the operator control interface. This handles serving the UI, as well as being the REST API interface for interacting with the Mavic object"""


from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
from drone import Mavic
from drone_state import MissionState
from probability_map import build_from_mission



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


@app.route("/mission", methods=["GET"])
def get_mission():
    """Return the current mission data and mission state."""
    robot = get_robot()
    return jsonify({
        "mission_state": robot.state.mission_state.value,
        "mission": robot.mission.to_dict(),
    })


@app.route("/mission", methods=["POST"])
def post_mission():
    """Submit mission data. On success the mission becomes ready."""
    robot = get_robot()

    # Rejects the request if the mission has already started
    if robot.state.mission_state not in (MissionState.IDLE, MissionState.READY):
        return jsonify({
            "status": "rejected",
            "errors": [{"field": None, "message": "mission can only be changed before it starts"}],
        }), 409

    # Reads the JSON body (empty means use defaults)
    if not request.data:
        incoming = {}
    else:
        incoming = request.get_json(silent=True)
        if not isinstance(incoming, dict):
            return jsonify({
                "status": "rejected",
                "errors": [{"field": None, "message": "body must be a JSON object"}],
            }), 400

    errors = robot.mission.submit(incoming)
    if errors:
        return jsonify({"status": "rejected", "errors": errors}), 400

    # builds the probability map from the accepted mission
    # and stores it on the robot. If the LKP is in water, replies with an error instead.
    try:
        robot.probability_grid = build_from_mission(robot.mission.to_dict())
    except ValueError as error:
        # Building the probability grid failed (LKP in water or off the map)
        # clear the old map set state to IDLE and return reject
        robot.probability_grid = None
        robot.state.mission_state = MissionState.IDLE
        return jsonify({
            "status": "rejected",
            "errors": [{"field": "last_known_position", "message": str(error)}],
        }), 400

    # Sets the state to READY and replies “accepted”
    robot.state.mission_state = MissionState.READY
    return jsonify({"status": "accepted", "mission_state": robot.state.mission_state.value})


@app.route("/probability_map", methods=["GET"])
def get_probability_map():
    """Return the current probability map, or 404 if no mission has been submitted."""
    robot = get_robot()
    if robot.probability_grid is None:
        return jsonify({"status": "not_ready"}), 404
    return jsonify(robot.probability_grid)

def run_server():
    app.run(host="localhost", port=5000, debug=False, use_reloader=False)

