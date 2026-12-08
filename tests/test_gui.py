"""Offscreen Qt tests that do not require a physical camera."""

import importlib.util
import os
import time
import unittest
from unittest.mock import Mock, patch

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
        with patch('camera_overlay.CaptureWorker') as capture_worker:
            widget = CameraOverlay(CameraSettings())
            try:
                _, mailbox, notify, status, _ = capture_worker.call_args.args
                status('')
                widget.show()
                app.processEvents()
                pixels = np.zeros((48, 64, 3), dtype=np.uint8)
                pixels[:, :, 2] = 255  # Red in BGR order.
                mailbox.publish(FramePacket(1, time.monotonic(), pixels, 30))
                notify()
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
                status('Test status')
                app.processEvents()
                widget.grab()
            finally:
                widget.close()
                app.processEvents()

    def test_preview_size_and_rotation_menu_rendering(self):
        from PySide6.QtWidgets import QApplication
        from camera_capture import CameraSettings
        from camera_overlay import CameraOverlay
        from framefloat_core import FramePacket

        app = QApplication.instance() or QApplication([])
        with patch('camera_overlay.CaptureWorker') as capture_worker:
            widget = CameraOverlay(CameraSettings())
            try:
                _, mailbox, notify, status, _ = capture_worker.call_args.args
                status('')
                widget.show()
                pixels = np.zeros((48, 64, 3), dtype=np.uint8)
                pixels[:, :32, 2] = 255
                pixels[:, 32:, 0] = 255
                mailbox.publish(FramePacket(1, time.monotonic(), pixels, 30))
                notify()
                app.processEvents()
                menu = widget._make_menu()
                sizes = next(a.menu() for a in menu.actions() if a.text() == 'Preview size')
                rotations = next(a.menu() for a in menu.actions() if a.text() == 'Rotation')
                next(a for a in sizes.actions() if a.text() == 'Small (320 px)').trigger()
                self.assertEqual((widget.width(), widget.height()), (320, 180))
                next(a for a in rotations.actions() if a.text() == 'Rotate 90° clockwise').trigger()
                self.assertEqual(widget.rotation, 90)
                self.assertEqual((widget.width(), widget.height()), (180, 320))
                app.processEvents()
                image = widget.grab().toImage()
                self.assertGreater(image.pixelColor(image.width() // 2, image.height() // 4).red(), 240)
                self.assertGreater(image.pixelColor(image.width() // 2, image.height() * 3 // 4).blue(), 240)
                next(a for a in rotations.actions() if a.text() == '180°').trigger()
                self.assertEqual((widget.width(), widget.height()), (320, 180))
                image = widget.grab().toImage()
                self.assertGreater(image.pixelColor(image.width() // 4, image.height() // 2).blue(), 240)
                widget._toggle_mirror()
                image = widget.grab().toImage()
                self.assertGreater(image.pixelColor(image.width() // 4, image.height() // 2).red(), 240)
                next(a for a in rotations.actions() if a.text() == '270°').trigger()
                self.assertEqual((widget.width(), widget.height()), (180, 320))
                next(a for a in rotations.actions() if a.text() == '0° (Normal)').trigger()
                self.assertEqual((widget.width(), widget.height()), (320, 180))
                with patch('camera_overlay.QInputDialog.getInt', return_value=(400, True)):
                    next(a for a in sizes.actions() if a.text() == 'Custom size…').trigger()
                self.assertEqual((widget.width(), widget.height()), (400, 225))
            finally:
                widget.close()
                app.processEvents()

    def test_camera_menu_retires_old_worker_and_uses_latest_selection(self):
        from PySide6.QtTest import QSignalSpy
        from PySide6.QtWidgets import QApplication
        from camera_capture import CameraSettings, CaptureInfo
        from camera_overlay import CameraOverlay
        from framefloat_core import FramePacket

        app = QApplication.instance() or QApplication([])
        old_worker = Mock()
        old_worker.is_running.return_value = True
        new_worker = Mock()
        settings = CameraSettings(width=640, height=480, fps=60, backend='dshow', pixel_format='yuy2')
        with patch('camera_overlay.CaptureWorker', side_effect=[old_worker, new_worker]) as capture_worker:
            widget = CameraOverlay(settings, diagnostics=True, mirror=True)
            try:
                _, old_mailbox, old_notify, old_status, old_info = capture_worker.call_args.args
                old_mailbox.publish(FramePacket(1, time.monotonic(), np.zeros((4, 8, 3), dtype=np.uint8), 60))
                old_notify()
                app.processEvents()
                self.assertFalse(widget._image.isNull())
                widget._set_rotation(90)
                widget._set_preview_size(320)
                preview_size = widget.size()

                menu = widget._make_menu()
                camera_menu = next(action.menu() for action in menu.actions() if action.text() == 'Camera')
                camera_actions = {action.text(): action for action in camera_menu.actions()}
                self.assertTrue(camera_actions['Camera 0'].isChecked())
                camera_actions['Camera 1'].trigger()
                self.assertEqual(widget.settings.index, 1)
                old_worker.request_stop.assert_called()
                self.assertTrue(widget._image.isNull())
                self.assertEqual(capture_worker.call_count, 1)

                with patch('camera_overlay.QInputDialog.getInt', return_value=(2, True)):
                    camera_actions['Other index…'].trigger()
                self.assertEqual(capture_worker.call_count, 1)
                timer = QSignalSpy(widget._switch_timer.timeout)
                old_worker.is_running.return_value = False
                self.assertTrue(timer.wait(1000))
                self.assertEqual(capture_worker.call_count, 2)
                new_worker.start.assert_called_once()
                new_settings, new_mailbox, new_notify, new_status, new_info = capture_worker.call_args.args
                self.assertEqual(new_settings, CameraSettings(2, 640, 480, 60, 'dshow', 'yuy2'))
                self.assertTrue(widget.diagnostics)
                self.assertTrue(widget.mirror)
                self.assertEqual(widget.rotation, 90)
                self.assertEqual(widget.size(), preview_size)

                info = CaptureInfo('new', 8, 4, 60, 'YUY2')
                packet = FramePacket(1, time.monotonic(), np.full((4, 8, 3), 255, dtype=np.uint8), 60)
                new_status('')
                new_info(info)
                new_mailbox.publish(packet)
                new_notify()
                old_status('Stale camera error')
                old_info(CaptureInfo('old', 8, 4, 60, 'YUY2'))
                old_mailbox.publish(FramePacket(2, time.monotonic(), np.zeros((4, 8, 3), dtype=np.uint8), 60))
                old_notify()
                app.processEvents()
                self.assertEqual(widget._status, '')
                self.assertEqual(widget._capture_info, info)
                self.assertIs(widget._packet, packet)
            finally:
                widget.close()
                app.processEvents()


if __name__ == '__main__':
    unittest.main()
