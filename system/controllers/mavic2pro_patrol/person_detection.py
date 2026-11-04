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

                # Share detection status with DroneState
                self.state.person_detected = len(results) > 0

                if self.state.person_detected:
                    print(f"Person detected: {len(results)}")

            except Exception as error:
                print(f"Error during detection: {error}")
            finally:
                self.future = None

        # Capture once per interval; never queues more than one inference at a time
        if now - self.last_capture >= self.CAPTURE_INTERVAL:
            if self.future is None:
                raw = self.camera.getImage()
                if raw is not None:
                    width = self.camera.getWidth()
                    height = self.camera.getHeight()
                    bgra = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
                    image = cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)

                    # Runs inference detection in background now without copying the image
                    self.future = self.executor.submit(self.detect, image)
            self.last_capture = now
