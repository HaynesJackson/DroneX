
from controller import Robot
from inference_sdk import (
    InferenceHTTPClient,
    InferenceConfiguration
)
from dotenv import load_dotenv
from pathlib import Path
import os
import cv2
import time

# Project setup
project_folder = Path(__file__).resolve().parents[2]
load_dotenv(project_folder / ".env")

api_key = os.getenv("ROBOFLOW_API_KEY")

if not api_key:
    raise RuntimeError("Roboflow API key not found!")

# Initialize Roboflow
client = InferenceHTTPClient(
    api_url="https://serverless.roboflow.com",
    api_key=api_key
).configure(
    InferenceConfiguration(api_key_transport="header")
)

# Initialize Webots
robot = Robot()
timestep = int(robot.getBasicTimeStep())

camera = robot.getDevice("camera")
camera.enable(timestep)

# Output directory
output_folder = project_folder / "camera_images"
output_folder.mkdir(exist_ok=True)

# Detection settings
CONFIDENCE_THRESHOLD = 0.50
INTERVAL_SECONDS = 5.0
MAX_REQUESTS = 5

request_count = 0
last_request_time = float("-inf")

print("Continuous detection started!")

while robot.step(timestep) != -1:

    current_time = time.monotonic()

    # Wait before processing another frame
    if current_time - last_request_time < INTERVAL_SECONDS:
        continue

    if request_count >= MAX_REQUESTS:
        print("Detection test completed!")
        break

    request_count += 1
    last_request_time = current_time

    # Capture current camera image
    image_path = output_folder / f"capture_{request_count:03d}.png"
    camera.saveImage(str(image_path), 100)

    print(f"Processing frame {request_count}...")

    try:
        # Send image to Roboflow
        result = client.run_workflow(
            workspace_name="haiden-taylor",
            workflow_id="low-poly-missing-person-detectio-1-rfdetr-nas-t1-c38d9b-workflow",
            images={"image": str(image_path)},
            use_cache=False
        )

        predictions = result[0]["predictions"]["predictions"]

        image = cv2.imread(str(image_path))

        if image is None:
            raise RuntimeError("Could not read captured image")

        detected_count = 0

        for prediction in predictions:

            label = prediction["class"]
            confidence = prediction["confidence"]

            if label != "Low-Poly Missing Person":
                continue

            if confidence < CONFIDENCE_THRESHOLD:
                continue

            detected_count += 1

            x = prediction["x"]
            y = prediction["y"]
            w = prediction["width"]
            h = prediction["height"]

            x1 = int(x - w / 2)
            y1 = int(y - h / 2)
            x2 = int(x + w / 2)
            y2 = int(y + h / 2)

            cv2.rectangle(
                image,
                (x1, y1),
                (x2, y2),
                (0, 255, 0),
                2
            )

            cv2.putText(
                image,
                f"{label}: {confidence:.2%}",
                (x1, max(y1 - 10, 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                2
            )

            print(
                f"PERSON DETECTED: {confidence:.2%}"
            )

        if detected_count == 0:
            print("No confident person detections.")

        # Save annotated frame
        output_path = (
            output_folder /
            f"detection_{request_count:03d}.png"
        )

        cv2.imwrite(str(output_path), image)
        print(f"Saved: {output_path.name}")
        # Display the annotated camera image
        cv2.imshow("Webots - Missing Person Detection", image)

        # Update the preview window
        cv2.waitKey(1)
        

    except Exception as error:
        print(f"Detection error: {error}")

print("Controller finished.")
print("Press any key in the detection window to close.")
cv2.waitKey(0)
cv2.destroyAllWindows()