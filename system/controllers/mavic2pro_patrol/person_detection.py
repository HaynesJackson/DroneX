"""RF-DETR person detection on the drone camera feed.

Inference runs on a worker thread so it never blocks the Webots loop.
Only the camera read and visualization use the Webots/main thread.
"""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import threading
from rfdetr import RFDETRLarge

import numpy as np
import cv2


class PersonDetector:
    CAPTURE_INTERVAL = 1.0  # seconds between captures
    MIN_STREAM_FPS = 5      # minimum allowed frames per second for the stream
    MAX_STREAM_FPS = 30     # maximum allowed frames per second for the stream
    DEFAULT_STREAM_FPS = 5  # default frames per second for the stream
    DEFAULT_STREAM_ENABLED = True  # default stream enabled state
    THRESHOLD = 0.5         # minimum confidence to count as a person
    JPEG_QUALITY = 70       # quality of the JPEG encoding for the stream

    def __init__(self, camera, state):
        self.camera = camera
        self.state = state

        # Load local model weights and config
        project = Path(__file__).resolve().parents[2]
        weights = project / "models" / "weights.pt"
        self.detection_folder = project / "camera_images"
        self.detection_folder.mkdir(parents=True, exist_ok=True)

        self.last_capture = -1.0
        self.last_stream_capture = -1.0 # separate timestamp so stream captures does not interfere with detection captures
        self.future = None
        self._jpeg_lock = threading.Lock() # lock to protect access to the latest JPEG frame
        self._latest_jpeg = None  
        self._stream_fps = self.DEFAULT_STREAM_FPS 
        self._stream_enabled = self.DEFAULT_STREAM_ENABLED 
        self._inference_frame = None

        print("Loading RF-DETR model...", flush=True)
        self.model = RFDETRLarge(pretrain_weights=str(weights), num_classes=1)
        print("RF-DETR model loaded.", flush=True)
        self.executor = ThreadPoolExecutor(max_workers=1)

    def detect(self, frame):
        # Run RF-DETR detection on the frame
        rgb_image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        return self.model.predict(rgb_image, threshold=self.THRESHOLD)

    def latest_jpeg(self):
        """Return the most recently published camera frame, if available."""
        with self._jpeg_lock:
            return self._latest_jpeg

    def stream_settings(self):
        with self._jpeg_lock:
            return self._stream_fps, self._stream_enabled

    def set_stream_settings(self, fps, enabled):
        if isinstance(fps, bool) or not isinstance(fps, int):
            raise ValueError("fps must be an integer")
        if not self.MIN_STREAM_FPS <= fps <= self.MAX_STREAM_FPS:
            raise ValueError(
                f"fps must be between {self.MIN_STREAM_FPS} and {self.MAX_STREAM_FPS}"
            )
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be a boolean")
        with self._jpeg_lock:
            self._stream_fps = fps
            self._stream_enabled = enabled
            if not enabled:
                self._latest_jpeg = None

    def update(self, now):
        """Call once per tick with the current sim time."""
        # Finished Inference is read on the main thread
        # Finished inference is read on the main thread
        if self.future is not None and self.future.done():
            try:
                results = self.future.result()

                self.state.person_detected = len(results) > 0

                if self.state.person_detected:
                    print(f"Person detected: {len(results)}")

                    # Only create a new pending detection if one isn't
                    # already waiting for operator confirmation.
                    if not self.state.detection_pending:
                        snapshot = self.create_detection_snapshot(
                            self._inference_frame,
                            results
                        )

                        if snapshot is not None:
                            self.state.detection_jpg = snapshot
                            self.state.detection_pending = True

                            # Record the drone's position when detection occurred.
                            self.state.detection_location = list(self.state.position)

                            if results.confidence is not None:
                                self.state.detection_confidence = float(
                                    max(results.confidence)
                                )

                elif not self.state.detection_pending:
                    self.state.detection_jpg = None
                    self.state.detection_confidence = None

            except Exception as error:
                print(f"Error during detection: {error}")

            finally:
                self.future = None
                self._inference_frame = None

        # Camera access stays on Webots' main thread. Publish a throttled
        # preview independently of inference, which remains on its worker.
        image = None
        stream_fps, stream_enabled = self.stream_settings()
        stream_due = (
            stream_enabled
            and now - self.last_stream_capture >= 1.0 / stream_fps
        )
        detection_due = now - self.last_capture >= self.CAPTURE_INTERVAL
        needs_detection_frame = detection_due and self.future is None
        if stream_due or needs_detection_frame:
            raw = self.camera.getImage()
            if raw is not None:
                width = self.camera.getWidth()
                height = self.camera.getHeight()
                bgra = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
                image = cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)
                if stream_due:
                    encoded, jpeg = cv2.imencode(
                        ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, self.JPEG_QUALITY]
                    )
                    if encoded:
                        with self._jpeg_lock:
                            self._latest_jpeg = jpeg.tobytes()
            if stream_due:
                self.last_stream_capture = now

        # Never queue more than one inference at a time. Inference uses the
        # latest sampled image and does not hold up publishing camera frames.
        if detection_due:
            if needs_detection_frame and image is not None:
                self._inference_frame = image.copy()
                self.future = self.executor.submit(self.detect, image)  
            self.last_capture = now
    def create_detection_snapshot(self, frame, results):
        """Draw detection bounding boxes and encode the snapshot as JPEG."""
        annotated = frame.copy()

        for i, box in enumerate(results.xyxy):
            x1, y1, x2, y2 = map(int, box)

            cv2.rectangle(
                annotated,
                (x1, y1),
                (x2, y2),
                (0, 255, 0),
                2
            )

            confidence = (
                float(results.confidence[i])
                if results.confidence is not None
                else 0.0
            )

            cv2.putText(
                annotated,
                f"Person: {confidence:.2f}",
                (x1, max(y1 - 10, 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2
            )

        encoded, jpeg = cv2.imencode(
            ".jpg",
            annotated,
            [cv2.IMWRITE_JPEG_QUALITY, self.JPEG_QUALITY]
        )

        return jpeg.tobytes() if encoded else None
