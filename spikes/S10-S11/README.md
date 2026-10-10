# Person Detection within webots simulation setup

This Project uses the webots camera and pipelines it to Roboflows hosted RF-DETR Object-detection model I created and this all happens through a python controller.
In current work python is only taking 1 frame every 5 seconds but it came be changed for finalization and more down the line testing.

Current issue with it is that it is run by an API call because the local model wouldn't work and its training was never succesful.

Current API key is in Haiden Taylors possession and can be requested for future expeiriments.
This is only a temporary solution as a proof of concept, I will continue to try and get a local model running

# Environment Flow
- Worked in a venv on Python 3.11.9
- Roboflow autheticates classification for the class Low-Poly Missing Person
- Python Controller manipulates Webots Camera to save frames and send through the pipeline
- A simple 5 frame test reported a 93% confidence rating with Model in front of camera.
- Program opens OpenCV to preview and look at annotated frames

# Requirments
- Current Setup was on Windows 11, but was ran on a venv
- Webots Current installation
- Python 3.11
- Py launcher
- Python Dependencies: inference-sdk, python-dotenv, opencv-python, and numpy
- py -3.11 -m pip install inference-sdk python-dotenv opencv-python numpy
- When running simulation change the camera controller to the one in this folder ![alt text](image.png)
- Store the API key in a .env file within the folder

# Configure Webots on the new computer

1. Open worlds/missing_person_test.wbt in Webots.
2. Select the root Robot node; its controller should be "camera_controller".
3. Under that Robot's `children`, check that there is a **Camera** named exactly `"camera"`.
4. Working camera test dimensions: `width 640`, `height 480`, `fieldOfView 1.0`.
5. In Tools -> Preferences, set the Python command to the new PC's virtual-environment Python interpreter, for example `C:\Users\YOUR_USERNAME\WebotsYOLO\.venv\Scripts\python.exe`,  `C:\Users\USERNAME\AppData\Local\Programs\Python\Python311\python.exe`
6. Save your world, Reset the simulation, then Run.
7. Open the Webots console for controller output and `camera_images/` for captured/annotated frames.
