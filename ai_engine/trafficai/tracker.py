"""ByteTrack multi-object tracker (Zhang et al., ECCV 2022).

Strong detections are matched first. Weak ones, usually vehicles that are partly
hidden, are then used only to extend tracks that already exist.
"""

from collections import Counter, deque
from dataclasses import dataclass

import numpy as np

from trafficai.types import Detection


def iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    top_left = np.maximum(a[:, None, :2], b[None, :, :2])
    bottom_right = np.minimum(a[:, None, 2:], b[None, :, 2:])
    overlap = np.clip(bottom_right - top_left, 0, None).prod(axis=2)
    area_a = (a[:, 2:] - a[:, :2]).prod(axis=1)
    area_b = (b[:, 2:] - b[:, :2]).prod(axis=1)
    return overlap / np.maximum(area_a[:, None] + area_b[None, :] - overlap, 1e-9)


def assign(cost: np.ndarray) -> list[tuple[int, int]]:
    """Hungarian algorithm: pairs of (row, column) with the lowest total cost."""
    if cost.shape[0] > cost.shape[1]:
        return sorted((row, column) for column, row in assign(cost.T))
    rows, columns = cost.shape
    # Index 0 is a sentinel, as in the classic shortest augmenting path version.
    row_price, column_price = np.zeros(rows + 1), np.zeros(columns + 1)
    owner = np.zeros(columns + 1, dtype=int)
    for row in range(1, rows + 1):
        owner[0], column = row, 0
        shortest = np.full(columns + 1, np.inf)
        previous = np.zeros(columns + 1, dtype=int)
        visited = np.zeros(columns + 1, dtype=bool)
        while owner[column]:
            visited[column] = True
            current = owner[column]
            reduced = cost[current - 1] - row_price[current] - column_price[1:]
            better = ~visited[1:] & (reduced < shortest[1:])
            shortest[1:][better] = reduced[better]
            previous[1:][better] = column
            candidates = np.where(visited, np.inf, shortest)
            candidates[0] = np.inf
            following = int(candidates.argmin())
            step = candidates[following]
            row_price[owner[visited]] += step
            column_price[visited] -= step
            shortest[~visited] -= step
            column = following
        while column:
            owner[column] = owner[previous[column]]
            column = previous[column]
    return sorted((int(owner[c]) - 1, c - 1) for c in range(1, columns + 1) if owner[c])


class _Kalman:
    """Constant-velocity filter over centre x, centre y, width and height."""

    _F = np.eye(8) + np.eye(8, k=4)
    _H = np.eye(4, 8)

    def __init__(self, box: np.ndarray) -> None:
        measured = _to_centre(box)
        self.x = np.concatenate([measured, np.zeros(4)])
        size = max(measured[2], measured[3])
        # Speed is unknown at first, so allow a large first jump.
        self.P = np.diag(np.array([0.1] * 4 + [0.5, 0.5, 0.1, 0.1]) * size) ** 2

    def predict(self) -> None:
        size = max(self.x[2], self.x[3], 1.0)
        q = np.diag(np.array([0.05] * 4 + [0.03, 0.03, 0.01, 0.01]) * size) ** 2
        self.x = self._F @ self.x
        self.P = self._F @ self.P @ self._F.T + q

    def update(self, box: np.ndarray) -> None:
        size = max(self.x[2], self.x[3], 1.0)
        r = np.eye(4) * (0.05 * size) ** 2
        s = self._H @ self.P @ self._H.T + r
        gain = np.linalg.solve(s, self._H @ self.P).T
        self.x = self.x + gain @ (_to_centre(box) - self._H @ self.x)
        self.P = (np.eye(8) - gain @ self._H) @ self.P

    @property
    def box(self) -> np.ndarray:
        cx, cy, w, h = self.x[:4]
        w, h = max(w, 1.0), max(h, 1.0)
        return np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2])


def _to_centre(box: np.ndarray) -> np.ndarray:
    x1, y1, x2, y2 = box
    return np.array([(x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1], dtype=float)


@dataclass(slots=True)
class Observation:
    seconds: float
    box: np.ndarray

    @property
    def ground(self) -> np.ndarray:
        """Where the vehicle meets the road: the middle of the box's lower edge."""
        return np.array([(self.box[0] + self.box[2]) / 2, self.box[3]])


class Track:
    def __init__(self, track_id: int, detection: Detection, seconds: float) -> None:
        self.id = track_id
        self.kalman = _Kalman(detection.box)
        self.labels: Counter[str] = Counter()
        self.score_total = 0.0
        self.hits = 0
        self.last_seen = seconds
        self.history: deque[Observation] = deque(maxlen=256)
        self._observe(detection, seconds)

    def _observe(self, detection: Detection, seconds: float) -> None:
        self.hits += 1
        self.last_seen = seconds
        self.score_total += detection.score
        self.labels[detection.label] += detection.score
        self.history.append(Observation(seconds, np.asarray(detection.box, dtype=float)))

    def update(self, detection: Detection, seconds: float) -> None:
        self.kalman.update(detection.box)
        self._observe(detection, seconds)

    @property
    def label(self) -> str:
        """Class with the most evidence so far, so one bad frame cannot change it."""
        return self.labels.most_common(1)[0][0]

    @property
    def score(self) -> float:
        return self.score_total / self.hits

    @property
    def box(self) -> np.ndarray:
        return self.history[-1].box


class ByteTracker:
    def __init__(
        self,
        high_score: float = 0.5,
        low_score: float = 0.1,
        min_iou: float = 0.2,
        lost_seconds: float = 1.5,
        min_hits: int = 3,
    ) -> None:
        self.high_score = high_score
        self.low_score = low_score
        self.min_iou = min_iou
        self.lost_seconds = lost_seconds
        self.min_hits = min_hits
        self.tracks: list[Track] = []
        self._next_id = 1

    def update(self, detections: list[Detection], seconds: float) -> list[Track]:
        """Advance one frame. Returns the confirmed tracks seen in this frame."""
        for track in self.tracks:
            track.kalman.predict()
        high = [d for d in detections if d.score >= self.high_score]
        low = [d for d in detections if self.low_score <= d.score < self.high_score]

        unmatched, new = self._associate(self.tracks, high, seconds, self.min_iou)
        # A weak box needs a clearer overlap, or background noise would take over.
        self._associate(unmatched, low, seconds, max(self.min_iou, 0.4))

        for detection in new:
            self.tracks.append(Track(self._next_id, detection, seconds))
            self._next_id += 1
        self.tracks = [
            t
            for t in self.tracks
            if seconds - t.last_seen <= (self.lost_seconds if t.hits >= self.min_hits else 0)
        ]
        return [t for t in self.tracks if t.last_seen == seconds and t.hits >= self.min_hits]

    @staticmethod
    def _associate(
        tracks: list[Track], detections: list[Detection], seconds: float, min_iou: float
    ) -> tuple[list[Track], list[Detection]]:
        if not tracks or not detections:
            return tracks, detections
        overlap = iou_matrix(
            np.array([t.kalman.box for t in tracks]), np.array([d.box for d in detections])
        )
        used_tracks, used_detections = set(), set()
        for row, column in assign(-overlap):
            if overlap[row, column] >= min_iou:
                tracks[row].update(detections[column], seconds)
                used_tracks.add(row)
                used_detections.add(column)
        return (
            [t for i, t in enumerate(tracks) if i not in used_tracks],
            [d for i, d in enumerate(detections) if i not in used_detections],
        )
