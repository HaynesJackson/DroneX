# Walking Skeleton

The walking skeleton for PA3 Lives in this folder.

## Getting Started Instructions

Download and install webots


```sh
# create a virtual envrionment (or don't) use python version 3.11
python -m venv .venv

# load virtual environment
source ./.venv/bin/activate

# install requirements
pip install flask numpy flask-cors rfdetr opencv-python shapely networkx pyproj
```

Webots needs to be pointed at the ABSOLUTE path of the python virtual environment. 
In Preferences > General > Python command Set it to the absolute path (eg: `/Users/dakot/projects/.venv/bin/python`)

In windows, this will look more like `C:\Users\dakot\projects\DroneX\venv\Scripts\python.exe`


## Demo

[Link to demo here]()

### Simple Architecture Overview

![img](PA3Thing.png)
[Interactive Version](https://excalidraw.com/#json=nksDULbbIi9ZlC_PK8J0g,pmIZY9t2io-UkU-TQL3qJg)

Webots robot controllers are just python scripts that interact with the webots API. 
Because of this, we brought in other python packages and directly interface with them within the controller.

Everything is in python, except for the UI. Flask functions as the REST API as the gateway for controlling the robot
 and the webserver for serving the UI.

The UI is at http://127.0.0.1:5000 after the drone controller starts. The map uses
the GPS reference from `WorldInfo` with WGS84 GPS and ENU axes. Reload Webots after
changing the world reference or map code to regenerate the terrain metadata.

Starting a mission places the missing person at a random land position inside the
LKP search radius and map boundaries. The range uses the submitted time, age,
mobility, and weather inputs. The person stays there for the mission. Reload the
Webots world after updating the spawn devices; flight waits for placement.

After placement is confirmed, the drone starts searching by flying to the
highest-probability eligible cell instead of the fixed patrol coordinates.
It follows a square spiral within that cell, preserves its progress during
lidar avoidance and operator interruptions, and continues to the next eligible cell.
Unreachable cells are reported as blocked/incomplete rather than completed.

The webUI calls 2 endpoints on the flask server. One is for sending operator inputs to the drone, such as `go here` or `fly in this pattern`. 
The second endpoint is polled every 100ms to get current flight information such as altitude and heading.

Object Detection is directly embedded in the python script 
and calls the webots robot API to get an image from the camera, 
then feeding it into the Object detection model.



- the major components used;
- how they are connected;
- how information or control flows through the prototype.
- This should remain lightweight. The purpose is to help explain the integration, not to produce a detailed formal architecture document.



# Dependencies
 - Requires Python version 3.11
 - rfdetr
 - torch
 - opencv-python
 - numpy
 - flask