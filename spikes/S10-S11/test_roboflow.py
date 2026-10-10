
import os
from inference_sdk import InferenceHTTPClient, InferenceConfiguration

api_key = os.environ.get("ROBOFLOW_API_KEY")

if not api_key:
    raise RuntimeError("ROBOFLOW_API_KEY is not set.")

client = InferenceHTTPClient(
    api_url="https://serverless.roboflow.com",
    api_key=api_key
).configure(
    InferenceConfiguration(api_key_transport="header")
)

result = client.run_workflow(
    workspace_name="haiden-taylor",
    workflow_id="low-poly-missing-person-detectio-1-rfdetr-nas-t1-c38d9b-workflow",
    images={
    "image": "camera_images/webots_capture.png"
    },
    use_cache=False
)

print("Roboflow response:")
print(result)



import cv2

# Load the test image
image = cv2.imread("camera_images/webots_capture.png")

if image is None:
    raise FileNotFoundError("Could not load test image.")

# Get predictions from Roboflow
predictions = result[0]["predictions"]["predictions"]

for prediction in predictions:
    label = prediction["class"]
    confidence = prediction["confidence"]

    # Only show confident missing-person detections
    if label != "Low-Poly Missing Person" or confidence < 0.50:
        continue

    x = prediction["x"]
    y = prediction["y"]
    w = prediction["width"]
    h = prediction["height"]

    # Convert center coordinates to corners
    x1 = int(x - w / 2)
    y1 = int(y - h / 2)
    x2 = int(x + w / 2)
    y2 = int(y + h / 2)

    # Draw bounding box
    cv2.rectangle(
        image, (x1, y1), (x2, y2),
        (0, 255, 0), 3
    )

    # Draw label and confidence
    text = f"{label}: {confidence:.2f}"

    cv2.putText(
        image, text,
        (x1, max(y1 - 10, 20)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        (0, 255, 0),
        2
    )

# Save and display results
cv2.imwrite("detection_result.png", image)

cv2.imshow("Missing Person Detection", image)
cv2.waitKey(0)
cv2.destroyAllWindows()
