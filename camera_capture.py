"""OpenCV acquisition on one worker thread; no GUI objects or polling."""

from dataclasses import dataclass
import platform
import threading
import time

import cv2
import numpy as np

from framefloat_core import FramePacket, LatestFrameMailbox, RateMeter


@dataclass(frozen=True)
class CameraSettings:
    index: int = 0
    width: int = 1280
    height: int = 720
    fps: int = 30
    backend: str = "auto"
    pixel_format: str = "mjpg"


@dataclass(frozen=True)
class CaptureInfo:
    backend: str
    width: int
    height: int
    driver_fps: float
    fourcc: str


def backend_candidates(backend, system=None):
    system = platform.system() if system is None else system
    if backend == "dshow":
        return [("DirectShow", cv2.CAP_DSHOW)]
    if backend == "msmf":
        return [("Media Foundation", cv2.CAP_MSMF)]
    if system == "Windows":
        return [("DirectShow", cv2.CAP_DSHOW), ("Media Foundation", cv2.CAP_MSMF),
                ("Auto", cv2.CAP_ANY)]
    return [("Auto", cv2.CAP_ANY)]


def fourcc_name(value):
    try:
        number = int(value)
        code = "".join(chr((number >> (8 * i)) & 0xFF) for i in range(4))
        return code if all(32 <= ord(ch) < 127 for ch in code) else "Unknown"
    except (ValueError, OverflowError, TypeError):
        return "Unknown"


class CaptureWorker:
    """Owns the camera for its entire lifetime, including release()."""

    def __init__(self, settings: CameraSettings, mailbox: LatestFrameMailbox,
                 notify, status, info):
        self.settings = settings
        self.mailbox = mailbox
        self.notify = notify
        self.status = status
        self.info = info
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, name="FrameFloat capture", daemon=True)
        self.sequence = 0

    def start(self):
        self.thread.start()

    def request_stop(self):
        self.stop_event.set()

    def is_running(self):
        return self.thread.is_alive()

    def stop(self):
        # Never release the capture from the GUI thread while read() is active.
        # Some Windows drivers can block in read(); the GUI must still close.
        self.request_stop()
        if self.is_running():
            self.thread.join(timeout=0.15)

    def _emit(self, callback, *args):
        if not self.stop_event.is_set():
            try:
                callback(*args)
            except RuntimeError:
                # A Qt receiver may already have been deleted during shutdown.
                if not self.stop_event.is_set():
                    raise

    def _configure(self, cap):
        s = self.settings
        if s.pixel_format != "auto":
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*s.pixel_format.upper()))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, s.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, s.height)
        cap.set(cv2.CAP_PROP_FPS, s.fps)
        # Advisory only; some DirectShow/MSMF drivers ignore this property.
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    def _read(self, cap, backend_name):
        meter = RateMeter()
        last_good = time.monotonic()
        received = False
        while not self.stop_event.is_set():
            ok, pixels = cap.read()
            now = time.monotonic()
            if self.stop_event.is_set():
                break
            if not ok or pixels is None or pixels.size == 0:
                if now - last_good > 2.5:
                    self._emit(self.status, f"No frames received from {backend_name}.")
                    return received
                self.stop_event.wait(0.02)
                continue

            # OpenCV normally delivers a fresh, contiguous uint8 BGR array.
            # Keep it in BGR so the GUI does not perform cvtColor() or copy().
            if pixels.dtype != np.uint8:
                self._emit(self.status, "Unsupported camera pixel depth.")
                return received
            if pixels.ndim == 2:
                pixels = cv2.cvtColor(pixels, cv2.COLOR_GRAY2BGR)
            elif pixels.ndim == 3 and pixels.shape[2] == 4:
                pixels = cv2.cvtColor(pixels, cv2.COLOR_BGRA2BGR)
            elif pixels.ndim != 3 or pixels.shape[2] != 3:
                self._emit(self.status, "Unsupported camera frame format.")
                return received
            if not pixels.flags.c_contiguous:
                pixels = np.ascontiguousarray(pixels)

            last_good = now
            if not received:
                received = True
                try:
                    actual_backend = cap.getBackendName()
                except (cv2.error, AttributeError):
                    actual_backend = backend_name
                self._emit(self.info, CaptureInfo(
                    actual_backend, pixels.shape[1], pixels.shape[0],
                    float(cap.get(cv2.CAP_PROP_FPS)),
                    fourcc_name(cap.get(cv2.CAP_PROP_FOURCC)),
                ))
                self._emit(self.status, "")
            self.sequence += 1
            packet = FramePacket(self.sequence, now, pixels, meter.tick(now))
            if self.mailbox.publish(packet):
                self._emit(self.notify)
        return received

    def _run(self):
        for name, backend in backend_candidates(self.settings.backend):
            if self.stop_event.is_set():
                return
            self._emit(self.status, f"Opening camera {self.settings.index} ({name})...")
            cap = None
            try:
                cap = cv2.VideoCapture(self.settings.index, backend)
                if not cap.isOpened():
                    continue
                self._configure(cap)
                if self._read(cap, name):
                    # If a working camera later stops, leave the last frame and
                    # error visible rather than silently switching devices.
                    return
            except (cv2.error, RuntimeError) as error:
                self._emit(self.status, f"{name}: {error}")
            finally:
                if cap is not None:
                    cap.release()
        self._emit(self.status, f"Camera {self.settings.index} unavailable. Check permissions or "
                   "right-click to choose another camera.")
