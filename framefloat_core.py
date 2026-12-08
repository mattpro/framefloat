"""Small, dependency-free primitives for the low-latency video pipeline."""

from collections import deque
from dataclasses import dataclass
from threading import Lock
from typing import Any
import time


@dataclass(frozen=True)
class FramePacket:
    sequence: int
    timestamp: float
    pixels: Any
    capture_fps: float = 0.0


class LatestFrameMailbox:
    """One frame slot and at most one outstanding consumer notification.

    The producer never waits for a slow renderer. Published arrays must not be
    mutated afterwards; the consumer owns its reference until the next frame.
    """

    def __init__(self):
        self._lock = Lock()
        self._latest = None
        self._pending = False

    def publish(self, packet: FramePacket) -> bool:
        """Replace the latest frame; return True if a wake-up is needed."""
        with self._lock:
            self._latest = packet
            if self._pending:
                return False
            self._pending = True
            return True

    def take(self):
        """Consume the newest frame and re-arm the producer notification."""
        with self._lock:
            packet = self._latest
            self._latest = None
            self._pending = False
            return packet


class RateMeter:
    """Rolling measured event rate, using a monotonic clock."""

    def __init__(self, window=2.0):
        self.window = window
        self.events = deque()

    def tick(self, now=None):
        now = time.monotonic() if now is None else now
        self.events.append(now)
        return self.rate(now)

    def rate(self, now=None):
        now = time.monotonic() if now is None else now
        while self.events and self.events[0] < now - self.window:
            self.events.popleft()
        if len(self.events) < 2:
            return 0.0
        span = self.events[-1] - self.events[0]
        if span <= 0:
            return 0.0
        # Include silence since the last event, but not during normal cadence.
        typical_interval = span / (len(self.events) - 1)
        span += max(0.0, now - self.events[-1] - typical_interval)
        return (len(self.events) - 1) / span


def cover_source_rect(source_w, source_h, target_w, target_h):
    """Centered source crop for an aspect-preserving, edge-to-edge preview."""
    if min(source_w, source_h, target_w, target_h) <= 0:
        raise ValueError("All dimensions must be positive")
    scale = max(target_w / source_w, target_h / source_h)
    width = min(float(source_w), target_w / scale)
    height = min(float(source_h), target_h / scale)
    return ((source_w - width) / 2, (source_h - height) / 2, width, height)


def oriented_size(width, height, rotation):
    """Size in camera-local coordinates for a quarter-turn rotation."""
    if rotation % 90:
        raise ValueError("Rotation must be a multiple of 90 degrees")
    return (height, width) if rotation % 180 else (width, height)


def fit_preview_size(width, height, long_edge, max_width, max_height,
                     min_width, min_height):
    """Scale a viewport to the requested long edge, bounded by the screen."""
    if min(width, height, long_edge, max_width, max_height, min_width, min_height) <= 0:
        raise ValueError("All dimensions must be positive")
    max_width = max(max_width, min_width)
    max_height = max(max_height, min_height)
    scale = long_edge / max(width, height)
    lower = max(min_width / width, min_height / height)
    upper = min(max_width / width, max_height / height)
    scale = min(max(scale, lower), upper)
    return (max(min_width, min(max_width, round(width * scale))),
            max(min_height, min(max_height, round(height * scale))))
