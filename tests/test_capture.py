import threading
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from camera_capture import CameraSettings, CaptureWorker, backend_candidates, fourcc_name
from framefloat_core import LatestFrameMailbox


class FakeCapture:
    def __init__(self):
        self.params = {}
        self.read_count = 0
        self.finished = threading.Event()
        self.released_by = None

    def isOpened(self):
        return True

    def set(self, key, value):
        self.params[key] = value
        return True

    def get(self, key):
        return self.params.get(key, 0)

    def getBackendName(self):
        return "FAKE"

    def read(self):
        if self.read_count < 3:
            self.read_count += 1
            return True, np.full((4, 8, 3), self.read_count, dtype=np.uint8)
        self.finished.set()
        return False, None

    def release(self):
        self.released_by = threading.get_ident()


class CaptureTests(unittest.TestCase):
    def test_backend_order_and_fourcc(self):
        self.assertEqual(backend_candidates("auto", "Windows")[0], ("DirectShow", cv2.CAP_DSHOW))
        self.assertEqual(backend_candidates("msmf", "Windows"), [("Media Foundation", cv2.CAP_MSMF)])
        self.assertEqual(fourcc_name(cv2.VideoWriter_fourcc(*"MJPG")), "MJPG")
        self.assertEqual(fourcc_name(0), "Unknown")

    def test_worker_negotiation_latest_frame_and_release(self):
        mailbox = LatestFrameMailbox()
        cap = FakeCapture()
        notifications, statuses, infos = [], [], []
        settings = CameraSettings(index=2, width=1280, height=720, fps=60, backend="dshow")
        worker = CaptureWorker(settings, mailbox, lambda: notifications.append(True),
                               statuses.append, infos.append)
        with patch('camera_capture.cv2.VideoCapture', return_value=cap) as open_camera:
            worker.start()
            try:
                self.assertTrue(cap.finished.wait(timeout=2))
            finally:
                worker.stop()
            open_camera.assert_called_once_with(2, cv2.CAP_DSHOW)
        self.assertFalse(worker.thread.is_alive())
        self.assertEqual(cap.params[cv2.CAP_PROP_FPS], 60)
        self.assertEqual(cap.params[cv2.CAP_PROP_FOURCC], cv2.VideoWriter_fourcc(*"MJPG"))
        self.assertEqual(len(notifications), 1)
        self.assertEqual(mailbox.take().sequence, 3)
        self.assertEqual(infos[0].backend, "FAKE")
        self.assertEqual((infos[0].width, infos[0].height), (8, 4))
        self.assertEqual(statuses[-1], "")
        self.assertEqual(cap.released_by, worker.thread.ident)
        self.assertNotEqual(cap.released_by, threading.get_ident())


if __name__ == '__main__':
    unittest.main()
