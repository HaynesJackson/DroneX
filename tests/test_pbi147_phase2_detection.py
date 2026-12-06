"""Exercise the real rejection and confirmation handlers with fixture inference."""
from concurrent.futures import Future
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "system/controllers/mavic2pro_patrol"))

import numpy  # Load before isolating the detector's optional imports.

import commands
from drone_state import DroneState, MissionState
from mission_log import MissionLog

fake_model = ModuleType("rfdetr")
fake_model.RFDETRLarge = Mock()
with patch.dict(sys.modules, {"rfdetr": fake_model, "cv2": ModuleType("cv2")}):
    from person_detection import PersonDetector


class Detections:
    def __init__(self, confidence):
        self.confidence = [confidence]

    def __len__(self):
        return 1


class DetectionRepair(unittest.TestCase):
    def setUp(self):
        self.detector = PersonDetector.__new__(PersonDetector)
        self.state = self.detector.state = DroneState()
        self.state.mission_state = MissionState.SEARCHING
        self.state.current_task = "probability_search"
        self.detector._snooze_until = 0
        self.detector.last_capture = 0
        self.detector.last_stream_capture = 0
        self.detector.future = None
        self.detector.stream_settings = lambda: (5, False)
        self.detector.camera = Mock()
        self.detector.camera.getImage.return_value = None
        self.detector.create_detection_snapshot = Mock(return_value=b"snapshot")
        self.now = 100
        self.robot = SimpleNamespace(state=self.state, person_detector=self.detector,
                                     getTime=lambda: self.now, mission_log=MissionLog())

    def publish_inference(self, confidence=.85):
        self.detector.future = Future()
        self.detector.future.set_result(Detections(confidence))
        self.detector._inference_frame = object()
        self.detector.update(self.now)

    def dispatch(self, kind):
        commands.dispatch(self.robot, {"type": kind, "params": {}})
        self.assertEqual(self.state.last_guidance["outcome"], commands.PLAN_UPDATED)

    def test_reject_processes_and_suppresses_repeat_for_five_seconds(self):
        self.publish_inference()
        self.assertTrue(self.state.detection_pending)
        self.dispatch("reject_detection")
        self.assertEqual(self.state.mission_state, MissionState.SEARCHING)
        self.assertFalse(self.state.detection_pending)
        self.assertIsNone(self.state.detection_jpg)
        self.assertEqual(len(self.robot.mission_log.events), 1)
        self.now = 104.9
        self.publish_inference()
        self.assertFalse(self.state.detection_pending)
        self.now = 105
        self.publish_inference()
        self.assertTrue(self.state.detection_pending)
        self.assertEqual(self.state.detection_id, 2)

    def test_confirm_keeps_evidence_and_uses_existing_return(self):
        self.publish_inference()
        self.robot.return_home = Mock()
        self.dispatch("confirm_detection")
        self.robot.return_home.assert_called_once_with("person found")
        self.assertEqual(self.state.mission_state, MissionState.FOUND)
        self.assertFalse(self.state.detection_pending)
        self.now += 10
        self.publish_inference()
        self.assertFalse(self.state.detection_pending)
        self.assertEqual(self.state.detection_id, 1)
        self.assertEqual(self.state.detection_jpg, b"snapshot")

    def test_delayed_inference_preserves_capture_position_and_time(self):
        frame = numpy.zeros((1, 1, 3), dtype=numpy.uint8)
        self.detector.camera.getImage.return_value = bytes(4)
        self.detector.camera.getWidth.return_value = 1
        self.detector.camera.getHeight.return_value = 1
        self.detector.executor = Mock()
        future = self.detector.executor.submit.return_value = Future()
        self.state.position = [1, 2, 3]
        self.state.position_valid = True
        cv = Mock(COLOR_BGRA2BGR=0, cvtColor=Mock(return_value=frame))
        with patch.dict(self.detector.update.__func__.__globals__, {"cv2": cv}):
            self.detector.update(100.125)
            self.state.position[:] = [9, 8, 7]
            future.set_result(Detections(.91))
            self.detector.update(102.25)
        self.assertEqual(self.state.detection_location, [1, 2, 3])
        self.assertEqual(self.state.detection_captured_at, 100.125)
        self.assertEqual(self.state.detection_detected_at, 102.25)
        self.robot.return_home = Mock()
        self.now = 105.75
        self.dispatch("confirm_detection")
        self.assertEqual(self.robot.mission_log.confirmed_detection, {
            "id": 1, "captured_at": 100.125, "detected_at": 102.25, "confirmed_at": 105.75,
            "confidence": .91, "location": [1, 2, 3], "location_source": "frame_capture",
        })
        self.assertEqual(self.robot.mission_log.confirmed_jpeg, b"snapshot")

    def test_reject_preserves_a_running_investigation(self):
        task = SimpleNamespace(name="investigate")
        self.robot.current_task = task
        self.state.current_task = "investigate"
        self.state.mission_state = MissionState.INVESTIGATING
        self.publish_inference()
        self.dispatch("reject_detection")
        self.assertIs(self.state.mission_state, MissionState.INVESTIGATING)
        self.assertIs(self.robot.current_task, task)

    def test_pending_evidence_stays_stable_and_return_does_not_alert(self):
        self.publish_inference()
        self.now += 2
        self.publish_inference(.91)
        self.assertEqual(self.state.detection_confidence, .85)
        self.assertEqual(self.state.detection_id, 1)
        self.state.detection_pending = False
        self.state.current_task = "return_home"
        self.now += 2
        self.publish_inference()
        self.assertFalse(self.state.detection_pending)
        self.assertEqual(self.state.detection_id, 1)


if __name__ == "__main__":
    unittest.main()
