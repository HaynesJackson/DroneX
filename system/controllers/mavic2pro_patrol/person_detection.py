"""RF-DETR person detection on the drone camera feed.

Inference runs on a worker thread so it never blocks the Webots loop.
Only the camera read and visualization use the Webots/main thread.
"""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from rfdetr import RFDETRLarge

import numpy as np
import cv2


class PersonDetector:
    CAPTURE_INTERVAL = 1.0  # seconds between captures
    THRESHOLD = 0.5         # minimum confidence to count as a person

    def __init__(self, camera, state):
        self.camera = camera
        self.state = state

        # Load local model weights and config
        project = Path(__file__).resolve().parents[2]
        weights = project / "models" / "weights.pt"
        self.detection_folder = project / "camera_images"
        self.detection_folder.mkdir(parents=True, exist_ok=True)

        self.last_capture = -1.0
        self.future = None
        self.frame = None

        print("Loading RF-DETR model...", flush=True)
        self.model = RFDETRLarge(pretrain_weights=str(weights), num_classes=1)
        print("RF-DETR model loaded.", flush=True)
        self.executor = ThreadPoolExecutor(max_workers=1)

    def detect(self, frame):
        # Run RF-DETR detection on the frame
        rgb_image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return self.model.predict(rgb_image, threshold=self.THRESHOLD)

    def update(self, now):
        """Call once per tick with the current sim time."""
        # Finished Inference is read on the main thread
        if self.future is not None and self.future.done():
            try:
                results = self.future.result()
                annotated = self.frame.copy()

                # Share detection status with DroneState
                self.state.person_detected = len(results) > 0

                for box, score in zip(results.xyxy, results.confidence):
                    x1, y1, x2, y2 = map(int, box)
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    label = f"Person: {score:.2%}"
                    cv2.putText(annotated, label, (x1, max(y1 - 10, 20)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
                    print(label)

                # cv2.imwrite(str(self.detection_folder / "drone_detection.png"), annotated)
                # cv2.imshow("Drone Detection", annotated)
                # cv2.waitKey(1)  # Needed for OpenCV window to update
            except Exception as error:
                print(f"Error during detection: {error}")
            finally:
                self.future = None
                self.frame = None

        # Capture once per interval; never queues more than one inference at a time
        if now - self.last_capture >= self.CAPTURE_INTERVAL:
            if self.future is None:
                raw = self.camera.getImage()
                if raw is not None:
                    width = self.camera.getWidth()
                    height = self.camera.getHeight()
                    bgra = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
                    image = cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
                    self.frame = image.copy()
                    self.future = self.executor.submit(self.detect, image.copy())
            self.last_capture = now
