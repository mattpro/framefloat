"""FrameFloat - a minimal always-on-top webcam preview for Windows."""

import argparse
import sys
import time
from dataclasses import replace
from functools import partial

from PySide6.QtCore import QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QWidget

from camera_capture import CameraSettings, CaptureWorker
from framefloat_core import (
    LatestFrameMailbox, RateMeter, cover_source_rect, fit_preview_size, oriented_size,
)


class CaptureSignals(QObject):
    frame_ready = Signal(int)
    status = Signal(int, str)
    info = Signal(int, object)


class CameraOverlay(QWidget):
    EDGE = 8
    MIN_W = 160
    MIN_H = 90

    def __init__(self, settings, diagnostics=False, mirror=False):
        super().__init__()
        self.setWindowTitle("FrameFloat")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(self.MIN_W, self.MIN_H)
        self.resize(640, 360)

        self.settings = settings
        self.diagnostics = diagnostics
        self.mirror = mirror
        self.rotation = 0
        self._packet = None  # Keeps the external QImage buffer alive.
        self._image = QImage()
        self._capture_info = None
        self._paint_rate = RateMeter()
        self._last_painted_sequence = 0
        self._painted_count = 0
        self._edges = set()
        self._press_global = None
        self._start_geometry = QRect()

        self._signals = CaptureSignals(self)
        self._signals.frame_ready.connect(self._receive_frame, Qt.ConnectionType.QueuedConnection)
        self._signals.status.connect(self._set_status, Qt.ConnectionType.QueuedConnection)
        self._signals.info.connect(self._set_info, Qt.ConnectionType.QueuedConnection)
        self._capture_generation = 0
        self._switch_timer = QTimer(self)
        self._switch_timer.setSingleShot(True)
        self._switch_timer.setInterval(50)
        self._switch_timer.timeout.connect(self._start_pending_capture)
        self._stats_timer = QTimer(self)
        self._stats_timer.setInterval(500)
        self._stats_timer.timeout.connect(self.update)
        if diagnostics:
            self._stats_timer.start()
        self._start_capture()

    def _start_capture(self):
        self._status = f"Opening camera {self.settings.index}..."
        self._mailbox = LatestFrameMailbox()
        generation = self._capture_generation
        self._worker = CaptureWorker(self.settings, self._mailbox,
                                     partial(self._signals.frame_ready.emit, generation),
                                     partial(self._signals.status.emit, generation),
                                     partial(self._signals.info.emit, generation))
        self._worker.start()
        self.update()

    def _switch_camera(self, index):
        if index == self.settings.index and self._worker.is_running():
            return
        self.settings = replace(self.settings, index=index)
        self._capture_generation += 1
        self._image = QImage()
        self._packet = None
        self._capture_info = None
        self._paint_rate = RateMeter()
        self._last_painted_sequence = 0
        self._painted_count = 0
        self._status = f"Switching to camera {index}..."
        self._worker.request_stop()
        self._start_pending_capture()
        self.update()

    def _start_pending_capture(self):
        # A driver may still be inside read(). Wait for the worker to release
        # the camera while keeping the window responsive.
        if self._worker.is_running():
            self._switch_timer.start()
            return
        self._switch_timer.stop()
        self._start_capture()

    @Slot(int)
    def _receive_frame(self, generation):
        if generation != self._capture_generation:
            return
        packet = self._mailbox.take()
        if packet is None:
            return
        frame = packet.pixels
        h, w = frame.shape[:2]
        # Borrow the immutable BGR frame directly. No RGB conversion, no
        # QImage.copy(), and no duplicate processing of the same sequence.
        image = QImage(frame.data, w, h, int(frame.strides[0]), QImage.Format.Format_BGR888)
        if not image.isNull():
            self._image = image  # Drop previous QImage before its owner.
            self._packet = packet
            self.update()       # Qt coalesces updates if rendering is busy.

    @Slot(int, str)
    def _set_status(self, generation, status):
        if generation != self._capture_generation:
            return
        self._status = status
        self.update()

    @Slot(int, object)
    def _set_info(self, generation, info):
        if generation != self._capture_generation:
            return
        self._capture_info = info
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        if not self._image.isNull() and self.width() and self.height():
            target_w, target_h = oriented_size(self.width(), self.height(), self.rotation)
            source = QRectF(*cover_source_rect(self._image.width(), self._image.height(),
                                              target_w, target_h))
            painter.save()
            painter.translate(self.width() / 2, self.height() / 2)
            # Mirror horizontally in screen coordinates, then rotate the camera image.
            if self.mirror:
                painter.scale(-1, 1)
            if self.rotation:
                painter.rotate(self.rotation)
            # No transformed QImage or extra frame buffer.
            painter.drawImage(QRectF(-target_w / 2, -target_h / 2, target_w, target_h),
                              self._image, source)
            painter.restore()
            if self._packet.sequence != self._last_painted_sequence:
                self._last_painted_sequence = self._packet.sequence
                self._painted_count += 1
                self._paint_rate.tick()
        else:
            painter.fillRect(self.rect(), Qt.GlobalColor.black)

        if self._status:
            painter.fillRect(self.rect(), QColor(0, 0, 0, 150))
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(self.rect().adjusted(12, 12, -12, -12),
                             Qt.AlignmentFlag.AlignCenter.value | Qt.TextFlag.TextWordWrap.value,
                             self._status)
        if self.diagnostics and self._packet is not None:
            self._draw_diagnostics(painter)
        painter.end()

    def _draw_diagnostics(self, painter):
        packet = self._packet
        age = time.monotonic() - packet.timestamp
        captured = packet.capture_fps if age < 1.5 else 0.0
        displayed = self._paint_rate.rate()
        # A frame is counted as displayed only on its first paintEvent.
        skipped = max(0, self._last_painted_sequence - self._painted_count)
        lines = [f"Capture {captured:.1f} fps  |  Paint {displayed:.1f} fps"]
        if self._capture_info:
            info = self._capture_info
            driver_fps = f"{info.driver_fps:g}" if info.driver_fps > 0 else "?"
            lines.append(f"{info.width}x{info.height}  {info.fourcc}  {info.backend}")
            lines.append(f"Requested {self.settings.fps}  |  Driver {driver_fps} fps")
        lines.append(f"Skipped {skipped}  |  Frame age {age * 1000:.0f} ms")
        font = painter.font()
        font.setPointSize(8)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        width = min(self.width() - 12, max(metrics.horizontalAdvance(line) for line in lines) + 16)
        height = metrics.lineSpacing() * len(lines) + 12
        painter.fillRect(QRect(6, 6, max(0, width), height), QColor(0, 0, 0, 185))
        painter.setPen(Qt.GlobalColor.white)
        for i, line in enumerate(lines):
            painter.drawText(14, 12 + metrics.ascent() + i * metrics.lineSpacing(), line)

    def _toggle_diagnostics(self):
        self.diagnostics = not self.diagnostics
        if self.diagnostics:
            self._stats_timer.start()
        else:
            self._stats_timer.stop()
        self.update()

    def _toggle_mirror(self):
        self.mirror = not self.mirror
        self.update()

    def _resize_preview(self, width, height, long_edge, center):
        available = self.screen().availableGeometry()
        width, height = fit_preview_size(
            width, height, long_edge, available.width(), available.height(),
            self.minimumWidth(), self.minimumHeight(),
        )
        x = max(available.left(), min(center.x() - width // 2, available.right() - width + 1))
        y = max(available.top(), min(center.y() - height // 2, available.bottom() - height + 1))
        self.setGeometry(x, y, width, height)

    def _set_preview_size(self, long_edge):
        geometry = self.geometry()
        self._resize_preview(geometry.width(), geometry.height(), long_edge, geometry.center())

    def _choose_preview_size(self):
        available = self.screen().availableGeometry()
        maximum = max(160, available.width(), available.height())
        value, accepted = QInputDialog.getInt(
            self, "Preview size", "Long edge (screen pixels):",
            min(max(self.width(), self.height()), maximum), 160, maximum,
        )
        if accepted:
            self._set_preview_size(value)

    def _set_rotation(self, degrees):
        if degrees % 90:
            raise ValueError("Rotation must be a multiple of 90 degrees")
        rotation = degrees % 360
        if rotation == self.rotation:
            return
        geometry = self.geometry()
        swap = (rotation - self.rotation) % 180 != 0
        self.rotation = rotation
        self.setMinimumSize(*oriented_size(self.MIN_W, self.MIN_H, rotation))
        if swap:
            self._resize_preview(geometry.height(), geometry.width(),
                                 max(geometry.width(), geometry.height()), geometry.center())
        self.update()

    def _edges_at(self, pos):
        edges = set()
        if pos.x() < self.EDGE:
            edges.add("left")
        elif pos.x() >= self.width() - self.EDGE:
            edges.add("right")
        if pos.y() < self.EDGE:
            edges.add("top")
        elif pos.y() >= self.height() - self.EDGE:
            edges.add("bottom")
        return edges

    def _update_cursor(self, pos):
        edges = self._edges_at(pos)
        if edges in ({"left", "top"}, {"right", "bottom"}):
            cursor = Qt.CursorShape.SizeFDiagCursor
        elif edges in ({"right", "top"}, {"left", "bottom"}):
            cursor = Qt.CursorShape.SizeBDiagCursor
        elif edges & {"left", "right"}:
            cursor = Qt.CursorShape.SizeHorCursor
        elif edges & {"top", "bottom"}:
            cursor = Qt.CursorShape.SizeVerCursor
        else:
            cursor = Qt.CursorShape.SizeAllCursor
        self.setCursor(cursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._start_geometry = self.geometry()
            self._edges = self._edges_at(event.position().toPoint())
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._press_global is None:
            self._update_cursor(event.position().toPoint())
            return
        delta = event.globalPosition().toPoint() - self._press_global
        if not self._edges:
            self.move(self._start_geometry.topLeft() + delta)
            return
        geometry = QRect(self._start_geometry)
        if "left" in self._edges:
            geometry.setLeft(min(geometry.right() - self.minimumWidth() + 1, geometry.left() + delta.x()))
        if "right" in self._edges:
            geometry.setRight(max(geometry.left() + self.minimumWidth() - 1, geometry.right() + delta.x()))
        if "top" in self._edges:
            geometry.setTop(min(geometry.bottom() - self.minimumHeight() + 1, geometry.top() + delta.y()))
        if "bottom" in self._edges:
            geometry.setBottom(max(geometry.top() + self.minimumHeight() - 1, geometry.bottom() + delta.y()))
        self.setGeometry(geometry)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = None
            self._edges.clear()
            self._update_cursor(event.position().toPoint())
        super().mouseReleaseEvent(event)

    def _choose_camera_index(self):
        index, accepted = QInputDialog.getInt(
            self, "Choose camera", "Camera index (starts at 0)",
            min(self.settings.index, 2_147_483_647), 0, 2_147_483_647,
        )
        if accepted:
            self._switch_camera(index)

    def _make_menu(self):
        menu = QMenu(self)
        cameras = menu.addMenu("Camera")
        for index in sorted({0, 1, self.settings.index}):
            camera = cameras.addAction(f"Camera {index}")
            camera.setCheckable(True)
            camera.setChecked(index == self.settings.index)
            camera.triggered.connect(lambda checked=False, selected=index: self._switch_camera(selected))
        cameras.addSeparator()
        cameras.addAction("Other index…", self._choose_camera_index)
        menu.addSeparator()

        sizes = menu.addMenu("Preview size")
        for label, long_edge in (("Small", 320), ("Medium", 480), ("Default", 640),
                                 ("Large", 960), ("Extra large", 1280)):
            action = sizes.addAction(f"{label} ({long_edge} px)")
            action.setCheckable(True)
            action.setChecked(max(self.width(), self.height()) == long_edge)
            action.triggered.connect(
                lambda checked=False, selected=long_edge: self._set_preview_size(selected)
            )
        sizes.addSeparator()
        sizes.addAction("Custom size…", self._choose_preview_size)

        rotations = menu.addMenu("Rotation")
        rotations.addAction("Rotate 90° clockwise", lambda: self._set_rotation(self.rotation + 90))
        rotations.addAction("Rotate 90° counterclockwise", lambda: self._set_rotation(self.rotation - 90))
        rotations.addSeparator()
        for label, degrees in (("0° (Normal)", 0), ("90°", 90), ("180°", 180), ("270°", 270)):
            action = rotations.addAction(label)
            action.setCheckable(True)
            action.setChecked(self.rotation == degrees)
            action.triggered.connect(
                lambda checked=False, selected=degrees: self._set_rotation(selected)
            )
        menu.addSeparator()
        diagnostics = menu.addAction("Show FPS diagnostics (F)")
        diagnostics.setCheckable(True)
        diagnostics.setChecked(self.diagnostics)
        diagnostics.triggered.connect(self._toggle_diagnostics)
        mirror = menu.addAction("Mirror camera (M)")
        mirror.setCheckable(True)
        mirror.setChecked(self.mirror)
        mirror.triggered.connect(self._toggle_mirror)
        menu.addSeparator()
        menu.addAction("Exit (Esc)", self.close)
        return menu

    def contextMenuEvent(self, event):
        menu = self._make_menu()
        menu.exec(event.globalPos())
        menu.deleteLater()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.key() == Qt.Key.Key_F and not event.isAutoRepeat():
            self._toggle_diagnostics()
        elif event.key() == Qt.Key.Key_M and not event.isAutoRepeat():
            self._toggle_mirror()
        else:
            super().keyPressEvent(event)

    def closeEvent(self, event):
        self._stats_timer.stop()
        self._switch_timer.stop()
        self._worker.stop()
        event.accept()
        # A Qt.Tool is not always counted as a primary application window.
        QTimer.singleShot(0, QApplication.instance().quit)


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def camera_index(value):
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("camera index must be >= 0")
    return number


def resolution(value):
    try:
        w, h = map(int, value.lower().split("x"))
        if min(w, h) <= 0:
            raise ValueError
        return w, h
    except ValueError:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT, e.g. 1280x720") from None


def main(argv=None):
    parser = argparse.ArgumentParser(description="FrameFloat | a low-latency floating webcam preview")
    parser.add_argument("legacy_camera", nargs="?", type=camera_index, help="camera index (legacy syntax)")
    parser.add_argument("--camera", type=camera_index, help="camera device index (default: 0)")
    parser.add_argument("--resolution", type=resolution, default=(1280, 720), metavar="WxH")
    parser.add_argument("--fps", type=positive_int, default=30, help="requested capture FPS (default: 30)")
    parser.add_argument("--backend", choices=("auto", "dshow", "msmf"), default="auto")
    parser.add_argument("--format", choices=("mjpg", "yuy2", "auto"), default="mjpg", dest="pixel_format")
    parser.add_argument("--stats", action="store_true", help="show measured FPS and negotiated camera format")
    parser.add_argument("--mirror", action="store_true", help="flip the preview horizontally")
    args = parser.parse_args(argv)
    index = args.camera if args.camera is not None else (args.legacy_camera or 0)
    settings = CameraSettings(index, *args.resolution, args.fps, args.backend, args.pixel_format)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("FrameFloat")
    window = CameraOverlay(settings, args.stats, args.mirror)
    window.show()
    window.raise_()
    window.activateWindow()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
