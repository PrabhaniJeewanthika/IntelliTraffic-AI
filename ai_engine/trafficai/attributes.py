"""Violations seen on the vehicle itself: helmet, seat belt and phone.

Each needs its own trained model. Without weights the module stays off and the
result says so; it never reports a guess.
"""

from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

from trafficai.config import SceneConfig, ViolationType
from trafficai.detectors import Detector
from trafficai.rules import Finding
from trafficai.tracker import Track


@dataclass(slots=True)
class _Votes:
    looked: int = 0
    scores: list[float] = field(default_factory=list)
    next_look: float = 0.0


@dataclass(slots=True)
class AttributeSpec:
    type: ViolationType
    vehicle_types: frozenset[str]
    region: tuple[float, float, float, float]  # crop relative to the vehicle box


_CABIN = frozenset({"CAR", "BUS", "TRUCK"})
SPECS = {
    # The rider's head is above the motorcycle's own box.
    ViolationType.NO_HELMET: AttributeSpec(
        ViolationType.NO_HELMET, frozenset({"MOTORCYCLE"}), (-0.15, -0.9, 1.15, 0.6)
    ),
    ViolationType.NO_SEAT_BELT: AttributeSpec(
        ViolationType.NO_SEAT_BELT, _CABIN, (0.0, 0.0, 1.0, 0.65)
    ),
    ViolationType.PHONE_USE: AttributeSpec(ViolationType.PHONE_USE, _CABIN, (0.0, 0.0, 1.0, 0.65)),
}

# Class names in the trained models that mean "violation".
VIOLATION_LABELS = {
    ViolationType.NO_HELMET: ("no-helmet", "no_helmet", "without helmet", "without_helmet"),
    ViolationType.NO_SEAT_BELT: ("no-seatbelt", "no_seatbelt", "no-seat-belt", "without_seatbelt"),
    ViolationType.PHONE_USE: ("phone", "cell phone", "using-phone", "mobile"),
}


class AttributeRule:
    look_every_seconds = 0.2
    min_pixels = 48
    min_positive = 3
    min_ratio = 0.6
    min_score = 0.5

    def __init__(self, spec: AttributeSpec, model: Detector) -> None:
        self.type = spec.type
        self.spec = spec
        self.model = model
        self._votes: dict[int, _Votes] = defaultdict(_Votes)

    def check(self, track: Track, seconds: float, frame: np.ndarray) -> Finding | None:
        if track.label not in self.spec.vehicle_types:
            return None
        votes = self._votes[track.id]
        if seconds < votes.next_look:
            return None
        crop = crop_region(frame, track.box, self.spec.region)
        if min(crop.shape[:2]) < self.min_pixels:
            return None  # too far away to judge
        votes.next_look = seconds + self.look_every_seconds
        votes.looked += 1
        best = max((d.score for d in self.model.detect([crop])[0]), default=0.0)
        if best >= self.min_score:
            votes.scores.append(best)
        positive = len(votes.scores)
        if positive < self.min_positive or positive / votes.looked < self.min_ratio:
            return None
        return Finding(
            float(np.mean(votes.scores)), {"positive_looks": positive, "looks": votes.looked}
        )


def crop_region(
    frame: np.ndarray, box: np.ndarray, region: tuple[float, float, float, float]
) -> np.ndarray:
    height, width = frame.shape[:2]
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    left, top = max(int(x1 + region[0] * w), 0), max(int(y1 + region[1] * h), 0)
    right, bottom = min(int(x1 + region[2] * w), width), min(int(y1 + region[3] * h), height)
    return frame[top : max(bottom, top), left : max(right, left)]


def build_attribute_rules(
    scene: SceneConfig, models: dict[ViolationType, Detector]
) -> tuple[list[AttributeRule], dict[str, str]]:
    rules, modules = [], {}
    for kind, spec in SPECS.items():
        if kind not in scene.enabled:
            modules[kind] = "switched off"
        elif kind not in models:
            modules[kind] = "needs a trained model"
        else:
            rules.append(AttributeRule(spec, models[kind]))
            modules[kind] = "active"
    return rules, modules
