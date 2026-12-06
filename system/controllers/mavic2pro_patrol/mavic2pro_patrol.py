"""We can't change the name of this file, (Webots Entry Point)
It initalizes and starts the mavic class and the webserver for operator dashboard"""

from drone import Mavic
import web_api

import threading


# To use this controller, the basicTimeStep should be set to 8 and the defaultDamping
# with a linear and angular damping both of 0.5
robot = Mavic()


# pass robot to control plane
web_api.init(robot_instance=robot)
robot.archive_terminal = web_api.archive_terminal

# Flask will block main thread, requires own thread

server_thread = threading.Thread(target=web_api.run_server, daemon=True) # Daemon makes sure thread is cleaned up upon exit
server_thread.start()

robot.run()
