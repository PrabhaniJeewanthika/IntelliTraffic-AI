"""Traffic light state from a fixed region of the image."""

from enum import StrEnum

import cv2
import numpy as np


class SignalState(StrEnum):
    RED = "RED"
    AMBER = "AMBER"
    GREEN = "GREEN"
    UNKNOWN = "UNKNOWN"


# Lit lamps are bright and saturated. OpenCV hue runs from 0 to 179.
_RANGES = {
    SignalState.RED: (((0, 110, 140), (9, 255, 255)), ((168, 110, 140), (179, 255, 255))),
    SignalState.AMBER: (((14, 110, 140), (34, 255, 255)),),
    SignalState.GREEN: (((42, 80, 120), (95, 255, 255)),),
}


def classify(roi: np.ndarray) -> SignalState:
    if roi.size == 0:
        return SignalState.UNKNOWN
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    counts = {
        state: sum(int(cv2.countNonZero(cv2.inRange(hsv, lo, hi))) for lo, hi in ranges)
        for state, ranges in _RANGES.items()
    }
    ranked = sorted(counts.items(), key=lambda item: item[1], reverse=True)
    (state, best), (_, second) = ranked[:2]
    if best < 0.02 * hsv.shape[0] * hsv.shape[1] or best < 1.5 * second:
        return SignalState.UNKNOWN
    return state


class SignalMonitor:
    """Accepts a new state only after several equal readings in a row."""

    def __init__(self, stable_frames: int = 3) -> None:
        self.stable_frames = stable_frames
        self.state = SignalState.UNKNOWN
        self.since = 0.0
        self._candidate = SignalState.UNKNOWN
        self._first_seen = 0.0
        self._count = 0

    def update(self, roi: np.ndarray, seconds: float) -> None:
        reading = classify(roi)
        if reading != self._candidate:
            self._candidate, self._first_seen, self._count = reading, seconds, 0
        self._count += 1
        if reading != self.state and self._count >= self.stable_frames:
            self.state, self.since = reading, self._first_seen

    def red_for(self, seconds: float) -> float | None:
        """Seconds since the light turned red, or None when it is not red."""
        return seconds - self.since if self.state == SignalState.RED else None
