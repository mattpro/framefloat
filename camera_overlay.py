import sys
import time
import threading
import cv2
from PySide6.QtCore import Qt, QTimer, QRect, QPoint
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication, QWidget


class CameraReader:
    """Continuously grabs frames on a background thread and keeps only the newest one."""

    def __init__(self, camera_index=0, width=1280, height=720, fps=30):
        self.cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
        if not self.cap.isOpened():
            raise RuntimeError(f"Nie można otworzyć kamery nr {camera_index}")

        # On Windows/USB webcams this is often the key to getting 30/60 FPS at 720p.
        self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, fps)
        self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        self.lock = threading.Lock()
        self.frame = None
        self.running = True
        self.thread = threading.Thread(target=self._capture_loop, daemon=True)
        self.thread.start()

    def _capture_loop(self):
        while self.running:
            ok, frame = self.cap.read()
            if not ok:
                time.sleep(0.005)
                continue
            with self.lock:
                self.frame = frame

    def get_latest(self):
        with self.lock:
            return self.frame

    def stop(self):
        self.running = False
        if self.thread.is_alive():
            self.thread.join(timeout=1.0)
        self.cap.release()


class CameraOverlay(QWidget):
    EDGE = 8
    MIN_W = 240
    MIN_H = 135

    def __init__(self, camera_index=0):
        super().__init__()

        self.setWindowTitle("Camera Overlay")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(self.MIN_W, self.MIN_H)
        self.resize(640, 360)

        self.camera = CameraReader(camera_index, width=1280, height=720, fps=30)

        self.frame = None
        self.last_frame_id = None
        self.dragging = False
        self.resizing = False
        self.resize_edges = set()
        self.press_global = QPoint()
        self.start_geometry = QRect()

        # The UI only paints the newest available frame. Camera capture never blocks this thread.
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_frame)
        self.timer.start(10)  # up to ~100 UI checks/s; actual FPS is dictated by the camera

    def update_frame(self):
        frame = self.camera.get_latest()
        if frame is None:
            return

        # Avoid holding a reference to a buffer that may be replaced in the capture thread.
        frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = frame.shape
        self.frame = QImage(
            frame.data, w, h, ch * w, QImage.Format.Format_RGB888
        ).copy()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.GlobalColor.black)

        if self.frame is None:
            return

        # FastTransformation is substantially cheaper for live video than SmoothTransformation.
        scaled = self.frame.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.FastTransformation,
        )
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        painter.drawImage(x, y, scaled)

    def edges_at(self, pos):
        edges = set()
        if pos.x() <= self.EDGE:
            edges.add("left")
        if pos.x() >= self.width() - self.EDGE:
            edges.add("right")
        if pos.y() <= self.EDGE:
            edges.add("top")
        if pos.y() >= self.height() - self.EDGE:
            edges.add("bottom")
        return edges

    def update_cursor(self, pos):
        edges = self.edges_at(pos)
        if edges in ({"left", "top"}, {"right", "bottom"}):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges in ({"right", "top"}, {"left", "bottom"}):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif "left" in edges or "right" in edges:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif "top" in edges or "bottom" in edges:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return

        self.press_global = event.globalPosition().toPoint()
        self.start_geometry = self.geometry()
        self.resize_edges = self.edges_at(event.position().toPoint())

        if self.resize_edges:
            self.resizing = True
        else:
            self.dragging = True

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()

        if not self.dragging and not self.resizing:
            self.update_cursor(pos)
            return

        current = event.globalPosition().toPoint()
        delta = current - self.press_global

        if self.dragging:
            self.move(self.start_geometry.topLeft() + delta)
            return

        g = QRect(self.start_geometry)

        if "left" in self.resize_edges:
            g.setLeft(min(g.right() - self.MIN_W, g.left() + delta.x()))
        if "right" in self.resize_edges:
            g.setRight(max(g.left() + self.MIN_W, g.right() + delta.x()))
        if "top" in self.resize_edges:
            g.setTop(min(g.bottom() - self.MIN_H, g.top() + delta.y()))
        if "bottom" in self.resize_edges:
            g.setBottom(max(g.top() + self.MIN_H, g.bottom() + delta.y()))

        self.setGeometry(g)

    def mouseReleaseEvent(self, event):
        self.dragging = False
        self.resizing = False
        self.resize_edges.clear()
        self.update_cursor(event.position().toPoint())

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        self.timer.stop()
        self.camera.stop()
        event.accept()


def main():
    camera_index = 0
    if len(sys.argv) > 1:
        camera_index = int(sys.argv[1])

    app = QApplication(sys.argv)
    window = CameraOverlay(camera_index)
    window.show()
    window.raise_()
    window.activateWindow()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
