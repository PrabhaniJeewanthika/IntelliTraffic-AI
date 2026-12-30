"""Rule-based violations, decided from a vehicle's track and the camera scene.

Each rule looks at one track per frame and returns measurements once it is sure.
The pipeline reports every rule at most once per track.
"""

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from trafficai.config import SceneConfig, ViolationType
from trafficai.geometry import RoadPlane, crosses, inside, side_of_line
from trafficai.signals import SignalMonitor
from trafficai.tracker import Track


@dataclass(slots=True)
class Finding:
    confidence: float  # certainty of the rule itself, 0..1
    measurements: dict[str, Any]


class Rule(Protocol):
    type: ViolationType

    def check(self, track: Track, seconds: float) -> Finding | None: ...


class SpeedRule:
    """Fits a straight line through road positions over time.

    A fit over many frames is far steadier than the distance between two frames,
    where one pixel of jitter can look like several km/h.
    """

    type = ViolationType.OVER_SPEEDING
    window_seconds = 1.0
    min_span_seconds = 0.4
    min_points = 5
    sustained = 3

    def __init__(self, scene: SceneConfig, width: int, height: int) -> None:
        assert scene.calibration and scene.speed_limit_kmh  # noqa: S101 - see build_rules
        self.plane = RoadPlane(scene.calibration, width, height)
        self.limit = scene.speed_limit_kmh
        self.tolerance = scene.speed_tolerance_kmh
        self.size = (width, height)
        self._over: dict[int, list[tuple[float, float]]] = defaultdict(list)

    def estimate(self, track: Track, seconds: float) -> tuple[float, float] | None:
        """Speed in km/h and the RMS distance of the points from the fit in metres."""
        points = [
            o
            for o in track.history
            if o.seconds >= seconds - self.window_seconds
            and self._whole(o.box)
            and self.plane.covers(o.ground)
        ]
        if len(points) < self.min_points:
            return None
        times = np.array([o.seconds for o in points])
        if times[-1] - times[0] < self.min_span_seconds:
            return None
        world = self.plane.to_world(np.array([o.ground for o in points]))
        design = np.column_stack([times - times.mean(), np.ones_like(times)])
        solution, *_ = np.linalg.lstsq(design, world, rcond=None)
        residual = float(np.sqrt(((world - design @ solution) ** 2).sum(axis=1).mean()))
        return float(np.linalg.norm(solution[0])) * 3.6, residual

    def _whole(self, box: np.ndarray) -> bool:
        """A box cut off by the frame edge has no usable ground point."""
        width, height = self.size
        return box[0] > 2 and box[1] > 2 and box[2] < width - 2 and box[3] < height - 2

    def check(self, track: Track, seconds: float) -> Finding | None:
        estimate = self.estimate(track, seconds)
        if estimate is None:
            return None
        speed, residual = estimate
        over = self._over[track.id]
        if speed <= self.limit + self.tolerance or residual > 1.0:
            over.clear()
            return None
        over.append((speed, residual))
        if len(over) < self.sustained:
            return None
        # The median of the sustained readings; the driver gets the benefit of the doubt.
        speed = float(np.median([s for s, _ in over]))
        return Finding(
            confidence=float(np.clip(1.0 - residual, 0.3, 0.99)),
            measurements={
                "speed_kmh": round(speed, 1),
                "speed_limit_kmh": self.limit,
                "tolerance_kmh": self.tolerance,
                "fit_error_m": round(residual, 3),
                "calibration_error_m": round(self.plane.reprojection_error_m, 3),
            },
        )


class RedLightRule:
    type = ViolationType.RED_LIGHT

    def __init__(self, scene: SceneConfig, width: int, height: int, signal: SignalMonitor) -> None:
        self.line = np.array(scene.stop_line) * (width, height)
        self.direction = _unit(scene.permitted_direction, width, height)
        self.grace = scene.red_grace_seconds
        self.signal = signal

    def check(self, track: Track, seconds: float) -> Finding | None:
        if len(track.history) < 2:
            return None
        before, now = track.history[-2].ground, track.history[-1].ground
        if not crosses(before, now, *self.line):
            return None
        if self.direction is not None and np.dot(now - before, self.direction) <= 0:
            return None  # leaving the junction, not entering it
        red_for = self.signal.red_for(seconds)
        if red_for is None or red_for < self.grace:
            return None
        return Finding(0.95, {"red_for_seconds": round(red_for, 2)})


class WrongWayRule:
    type = ViolationType.WRONG_WAY
    window_seconds = 1.0
    max_cosine = -0.7  # within about 45 degrees of the opposite direction
    sustained = 3

    def __init__(self, scene: SceneConfig, width: int, height: int) -> None:
        self.direction = _unit(scene.permitted_direction, width, height)
        self._count: dict[int, int] = defaultdict(int)

    def check(self, track: Track, seconds: float) -> Finding | None:
        recent = [o for o in track.history if o.seconds >= seconds - self.window_seconds]
        if len(recent) < 4:
            return None
        move = recent[-1].ground - recent[0].ground
        distance = float(np.linalg.norm(move))
        box = track.box
        # Ignore small shifts: a waiting vehicle's box always jitters a little.
        if distance < 0.5 * max(box[2] - box[0], box[3] - box[1]):
            return None
        cosine = float(np.dot(move / distance, self.direction))
        self._count[track.id] = self._count[track.id] + 1 if cosine <= self.max_cosine else 0
        if self._count[track.id] < self.sustained:
            return None
        return Finding(
            min(0.99, abs(cosine)),
            {"angle_from_permitted_deg": round(float(np.degrees(np.arccos(max(cosine, -1)))), 1)},
        )


class ParkingRule:
    type = ViolationType.ILLEGAL_PARKING

    def __init__(self, scene: SceneConfig, width: int, height: int) -> None:
        self.zones = [np.array(zone) * (width, height) for zone in scene.no_parking_zones]
        self.limit = scene.parking_seconds
        self._anchor: dict[int, tuple[float, np.ndarray]] = {}

    def check(self, track: Track, seconds: float) -> Finding | None:
        ground, box = track.history[-1].ground, track.box
        if not any(inside(zone, ground) for zone in self.zones):
            self._anchor.pop(track.id, None)
            return None
        start, where = self._anchor.get(track.id, (seconds, ground))
        if np.linalg.norm(ground - where) > 0.25 * max(box[2] - box[0], box[3] - box[1]):
            start, where = seconds, ground  # it moved, so the clock starts again
        self._anchor[track.id] = (start, where)
        stopped = seconds - start
        if stopped < self.limit:
            return None
        return Finding(0.95, {"stopped_seconds": round(stopped, 1), "allowed_seconds": self.limit})


class LaneRule:
    type = ViolationType.LANE_VIOLATION
    settled_points = 4

    def __init__(self, scene: SceneConfig, width: int, height: int) -> None:
        self.lines = [np.array(line) * (width, height) for line in scene.solid_lane_lines]
        self._origin: dict[tuple[int, int], bool] = {}

    def check(self, track: Track, seconds: float) -> Finding | None:
        if len(track.history) < 2:
            return None
        before, now = track.history[-2].ground, track.history[-1].ground
        for index, (a, b) in enumerate(self.lines):
            key = (track.id, index)
            if key not in self._origin:
                if crosses(before, now, a, b):
                    self._origin[key] = side_of_line(before, a, b) > 0
                continue
            # Decide once the vehicle has settled on one side of the line.
            recent = list(track.history)[-self.settled_points :]
            sides = {side_of_line(o.ground, a, b) > 0 for o in recent}
            if len(sides) == 1 and self._origin.pop(key) not in sides:
                return Finding(0.85, {"lane_line": index + 1})
        return None


def _unit(vector: tuple[float, float] | None, width: int, height: int) -> np.ndarray | None:
    if vector is None:
        return None
    scaled = np.array(vector, dtype=float) * (width, height)
    return scaled / np.linalg.norm(scaled)


def build_rules(
    scene: SceneConfig, width: int, height: int, signal: SignalMonitor
) -> tuple[list[Rule], dict[str, str]]:
    """Create the rules this camera is set up for, and say why others are off."""
    plan = [
        (
            ViolationType.OVER_SPEEDING,
            scene.calibration is not None and scene.speed_limit_kmh is not None,
            "needs a calibrated camera and a speed limit",
            lambda: SpeedRule(scene, width, height),
        ),
        (
            ViolationType.RED_LIGHT,
            scene.stop_line is not None and scene.signal_roi is not None,
            "needs a stop line and a traffic light area",
            lambda: RedLightRule(scene, width, height, signal),
        ),
        (
            ViolationType.WRONG_WAY,
            scene.permitted_direction is not None,
            "needs a permitted direction",
            lambda: WrongWayRule(scene, width, height),
        ),
        (
            ViolationType.ILLEGAL_PARKING,
            bool(scene.no_parking_zones),
            "needs a no-parking zone",
            lambda: ParkingRule(scene, width, height),
        ),
        (
            ViolationType.LANE_VIOLATION,
            bool(scene.solid_lane_lines),
            "needs a solid lane line",
            lambda: LaneRule(scene, width, height),
        ),
    ]
    rules: list[Rule] = []
    modules: dict[str, str] = {}
    for kind, ready, missing, create in plan:
        if kind not in scene.enabled:
            modules[kind] = "switched off"
        elif not ready:
            modules[kind] = missing
        else:
            rules.append(create())
            modules[kind] = "active"
    return rules, modules
