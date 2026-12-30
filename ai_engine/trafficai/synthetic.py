"""Computer-drawn traffic with known answers.

Used for automated tests and for trying the platform without model weights. The
drawn vehicles carry exact speeds, so the measured speed can be checked. Results
on this video say nothing about accuracy on real roads.
"""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from trafficai.config import SceneConfig
from trafficai.types import Detection

WIDTH, HEIGHT, FPS = 1280, 720, 25
PIXELS_PER_METRE = 20  # a flat, top-down style road: 64 m x 36 m

# Each vehicle type is drawn in one hue so the matching detector can find it.
_COLOURS = {
    "CAR": (200, 90, 20),
    "MOTORCYCLE": (170, 20, 170),
    "BUS": (20, 170, 200),
    "TRUCK": (60, 140, 40),
}
_SIZES = {"CAR": (150, 90), "MOTORCYCLE": (140, 84), "BUS": (240, 110), "TRUCK": (220, 110)}


@dataclass(frozen=True, slots=True)
class Actor:
    vehicle_type: str
    plate: str | None
    start: tuple[float, float]  # centre in pixels at `enters`
    speed_kmh: float
    direction: tuple[float, float]
    enters: float = 0.0
    leaves: float = 1e9

    def box(self, seconds: float) -> np.ndarray | None:
        if not self.enters <= seconds <= self.leaves:
            return None
        travelled = self.speed_kmh / 3.6 * PIXELS_PER_METRE * (seconds - self.enters)
        length = float(np.hypot(*self.direction))
        x = self.start[0] + self.direction[0] / length * travelled
        y = self.start[1] + self.direction[1] / length * travelled
        w, h = _SIZES[self.vehicle_type]
        box = np.array([x - w / 2, y - h / 2, x + w / 2, y + h / 2])
        return box if box[2] > 0 and box[0] < WIDTH and box[3] > 0 and box[1] < HEIGHT else None


DEMO_ACTORS = (
    Actor("CAR", "WP CAB-1234", (-70, 200), 72, (1, 0), enters=0.4),
    Actor("BUS", "WP NB-5678", (-120, 330), 40, (1, 0), enters=0.4),
    Actor("MOTORCYCLE", "WP BFG-4321", (1330, 460), 36, (-1, 0), enters=2.0),
    Actor("TRUCK", None, (1000, 610), 0, (1, 0), enters=0.0),
    Actor("CAR", "CP KX-9087", (-70, 200), 45, (1, 0), enters=7.2),
)
DEMO_SECONDS = 14.0
_RED_FROM, _RED_UNTIL = 4.0, 6.5

DEMO_SCENE = SceneConfig.model_validate(
    {
        "calibration": {
            "image_points": [[0, 0], [1, 0], [1, 1], [0, 1]],
            "world_points": [[0, 0], [64, 0], [64, 36], [0, 36]],
        },
        "speed_limit_kmh": 50,
        "stop_line": [[0.75, 0.38], [0.75, 0.55]],
        "signal_roi": [0.94, 0.02, 0.985, 0.17],
        "permitted_direction": [1, 0],
        "no_parking_zones": [[[0.6, 0.78], [0.98, 0.78], [0.98, 0.99], [0.6, 0.99]]],
        "parking_seconds": 10,
        "solid_lane_lines": [],
    }
)


def _draw(seconds: float, actors: tuple[Actor, ...]) -> np.ndarray:
    frame = np.full((HEIGHT, WIDTH, 3), 92, np.uint8)
    for y in (130, 265, 395, 535):
        cv2.line(frame, (0, y), (WIDTH, y), (200, 200, 200), 2)
    cv2.line(frame, (960, 270), (960, 395), (255, 255, 255), 6)
    red = _RED_FROM <= seconds < _RED_UNTIL
    cv2.rectangle(frame, (1203, 14), (1260, 122), (20, 20, 20), -1)
    cv2.circle(frame, (1231, 42), 20, (30, 30, 240) if red else (40, 40, 60), -1)
    cv2.circle(frame, (1231, 94), 20, (40, 60, 40) if red else (60, 220, 40), -1)
    for actor in actors:
        box = actor.box(seconds)
        if box is None:
            continue
        x1, y1, x2, y2 = box.astype(int)
        cv2.rectangle(frame, (x1, y1), (x2, y2), _COLOURS[actor.vehicle_type], -1)
        if actor.plate:
            left, top = (x1 + x2) // 2 - 50, y2 - 38
            cv2.rectangle(frame, (left, top), (left + 100, top + 28), (235, 235, 235), -1)
            cv2.putText(
                frame,
                actor.plate.replace("-", " "),
                (left + 4, top + 19),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.42,
                (10, 10, 10),
                1,
                cv2.LINE_AA,
            )
    return frame


def write_video(
    path: Path | str, actors: tuple[Actor, ...] = DEMO_ACTORS, seconds: float = DEMO_SECONDS
) -> None:
    codec = "VP80" if str(path).endswith(".webm") else "mp4v"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter.fourcc(*codec), FPS, (WIDTH, HEIGHT))
    if not writer.isOpened():
        raise RuntimeError(f"cannot write {path}")
    for index in range(int(seconds * FPS)):
        writer.write(_draw(index / FPS, actors))
    writer.release()


class SyntheticDetector:
    """Finds the drawn vehicles by colour. Useless on real video, by design."""

    name = "synthetic-colour-detector"

    def detect(self, frames: list[np.ndarray]) -> list[list[Detection]]:
        return [self._detect(frame) for frame in frames]

    @staticmethod
    def _detect(frame: np.ndarray) -> list[Detection]:
        found = []
        for label, colour in _COLOURS.items():
            low = np.clip(np.array(colour) - 30, 0, 255)
            high = np.clip(np.array(colour) + 30, 0, 255)
            mask = cv2.inRange(frame, low.astype(np.uint8), high.astype(np.uint8))
            mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for contour in contours:
                x, y, w, h = cv2.boundingRect(contour)
                if w * h >= 2500 and h >= 40:
                    found.append(Detection(np.array([x, y, x + w, y + h], float), 0.95, label))
        return found
