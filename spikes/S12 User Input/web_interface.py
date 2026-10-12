import threading
from flask import Flask, jsonify, request
from controller import Robot

"""An example of IPC using flask for a webots robot. - Dakota Roth"""

app = Flask(__name__)

# Shared data between Flask and Webots loop
telemetry_data = {"distance": 0.0}
robot_command = {"speed": 0.0}

@app.route('/telemetry', methods=['GET'])
def get_telemetry():
    return jsonify(telemetry_data)

@app.route('/command', methods=['POST'])
def post_command():
    global robot_command
    data = request.json
    robot_command['speed'] = float(data.get('speed', 0.0))
    return jsonify({"status": "success"})

def run_flask():
    # Run flask on localhost
    app.run(host='127.0.0.1', port=5000, debug=False, use_reloader=False)

# Start Flask in a separate thread
flask_thread = threading.Thread(target=run_flask, daemon=True)
flask_thread.start()

# Main Webots Loop
robot = Robot()


timestep = int(robot.getBasicTimeStep())
ds = robot.getDevice("ps0") # Example sensor
ds.enable(timestep)

leftMotor = robot.getDevice("left wheel motor")
rightMotor = robot.getDevice("right wheel motor")

while robot.step(timestep) != -1:
    # 1. Update telemetry for Flask to read
    telemetry_data["distance"] = ds.getValue()
    
    # 2. Read commands sent by Flask UI
    current_speed = robot_command["speed"]
    # (Apply current_speed to your motors here...)
    leftMotor.setPosition(current_speed)
    rightMotor.setPosition(current_speed)
    
