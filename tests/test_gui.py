"""An offscreen Qt smoke test, with no physical camera required."""

import importlib.util
import os
import time
import unittest
from unittest.mock import patch

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
HAS_QT = importlib.util.find_spec('PySide6') is not None


@unittest.skipUnless(HAS_QT, 'PySide6 is not installed')
class GuiSmokeTests(unittest.TestCase):
    def test_render_bgr_buffer_and_controls(self):
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        from camera_capture import CameraSettings
        from camera_overlay import CameraOverlay
        from framefloat_core import FramePacket

        app = QApplication.instance() or QApplication([])
        with patch('camera_overlay.CaptureWorker'):
            widget = CameraOverlay(CameraSettings())
            try:
                widget._set_status('')
                widget.show()
                app.processEvents()
                pixels = np.zeros((48, 64, 3), dtype=np.uint8)
                pixels[:, :, 2] = 255  # Red in BGR order.
                widget._mailbox.publish(FramePacket(1, time.monotonic(), pixels, 30))
                widget._receive_frame()
                del pixels
                app.processEvents()
                image = widget.grab().toImage()
                center = image.pixelColor(image.width() // 2, image.height() // 2)
                self.assertGreater(center.red(), 240)
                self.assertLess(center.blue(), 15)
                self.assertTrue(widget.windowFlags() & Qt.WindowType.FramelessWindowHint)
                self.assertTrue(widget.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
                widget._toggle_diagnostics()
                self.assertTrue(widget.diagnostics)
                widget._toggle_mirror()
                self.assertTrue(widget.mirror)
                widget._set_status('Test status')
                widget.grab()
            finally:
                widget.close()


if __name__ == '__main__':
    unittest.main()
