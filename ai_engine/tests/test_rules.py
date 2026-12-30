import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from trafficai.anpr import PlateReader
from trafficai.config import SceneConfig
from trafficai.rules import LaneRule, ParkingRule, RedLightRule, SpeedRule, WrongWayRule
from trafficai.signals import SignalMonitor, SignalState, classify
from trafficai.tracker import ByteTracker
from trafficai.types import Detection

W, H = 1000, 500


def drive(rule, positions, fps=10):
    """Move one car through ground points and return the first finding."""
    tracker = ByteTracker(min_iou=0.05)
    for i, (x, y) in enumerate(positions):
        box = np.array([x - 50.0, y - 60.0, x + 50.0, y])
        for track in tracker.update([Detection(box, 0.9, "CAR")], i / fps):
            if finding := rule.check(track, i / fps):
                return finding
    return None


def speed_rule(limit=50):
    # A perspective view: the far edge of the road looks half as wide.
    scene = SceneConfig.model_validate(
        {
            "calibration": {
                "image_points": [[0.25, 0.2], [0.75, 0.2], [1, 1], [0, 1]],
                "world_points": [[0, 40], [20, 40], [20, 0], [0, 0]],
            },
            "speed_limit_kmh": limit,
        }
    )
    return SpeedRule(scene, W, H)


def ground_path(rule, speed_kmh, fps=10):
    to_image = np.linalg.inv(rule.plane._matrix)
    metres = np.arange(3, 37, speed_kmh / 3.6 / fps)
    world = np.array([[10.0, m] for m in metres]).reshape(-1, 1, 2)
    return cv2.perspectiveTransform(world, to_image).reshape(-1, 2)


@pytest.mark.parametrize("speed", [60, 75, 90])
def test_speed_is_right_despite_perspective(speed):
    rule = speed_rule()
    finding = drive(rule, ground_path(rule, speed))
    assert finding is not None
    assert finding.measurements["speed_kmh"] == pytest.approx(speed, abs=1)


@pytest.mark.parametrize("speed", [30, 50, 54])
def test_speed_within_tolerance_is_not_reported(speed):
    rule = speed_rule()
    assert drive(rule, ground_path(rule, speed)) is None


def red_rule(red_from):
    scene = SceneConfig.model_validate(
        {
            "stop_line": [[0.5, 0], [0.5, 1]],
            "signal_roi": [0, 0, 0.1, 0.1],
            "permitted_direction": [1, 0],
        }
    )
    signal = SignalMonitor()
    signal.state, signal.since = SignalState.RED, red_from
    return RedLightRule(scene, W, H, signal)


def test_red_light():
    forward = [(x, 300) for x in range(300, 700, 20)]  # reaches the line at 1.0 s
    assert drive(red_rule(0.0), forward) is not None
    assert drive(red_rule(0.9), forward) is None  # inside the grace period
    assert drive(red_rule(0.0), forward[::-1]) is None  # coming the other way
    assert drive(red_rule(0.0), forward[:10]) is None  # stops before the line


def test_wrong_way():
    rule = WrongWayRule(SceneConfig(permitted_direction=(1, 0)), W, H)
    left = [(x, 300) for x in range(800, 200, -20)]
    assert drive(rule, left) is not None
    assert drive(rule, left[::-1]) is None
    assert drive(rule, [(500 + (i % 3), 300) for i in range(40)]) is None


def test_parking_clock_restarts_when_the_vehicle_moves():
    zone = [(0.2, 0.2), (0.9, 0.2), (0.9, 0.9), (0.2, 0.9)]
    scene = SceneConfig(no_parking_zones=[zone], parking_seconds=3)
    parked = [(500, 300)] * 25
    assert drive(ParkingRule(scene, W, H), parked) is None
    assert drive(ParkingRule(scene, W, H), parked + [(500, 300)] * 10) is not None
    assert drive(ParkingRule(scene, W, H), parked + [(560, 300)] * 25) is None


def test_lane_needs_a_full_crossing():
    scene = SceneConfig(solid_lane_lines=[((0, 0.6), (1, 0.6))])
    crossing = [(200 + 20 * i, 280 + min(4 * i, 60)) for i in range(25)]
    touching = [(200 + 20 * i, 302 if i == 12 else 290) for i in range(25)]
    assert drive(LaneRule(scene, W, H), crossing) is not None
    assert drive(LaneRule(scene, W, H), touching) is None


@pytest.mark.parametrize(
    ("colour", "state"),
    [
        ((30, 30, 240), SignalState.RED),
        ((20, 170, 250), SignalState.AMBER),
        ((60, 220, 40), SignalState.GREEN),
        ((60, 60, 60), SignalState.UNKNOWN),
    ],
)
def test_signal_colours(colour, state):
    image = np.full((60, 24, 3), 25, np.uint8)
    cv2.circle(image, (12, 15), 9, colour, -1)
    assert classify(image) == state


class FakeText:
    name = "fake"

    def __init__(self, *answers):
        self.answers = iter(answers)

    def read(self, image):
        return next(self.answers)


class WholeImage:
    name = "whole"

    def detect(self, frames):
        return [[Detection(np.array([0, 0, 60, 30]), 0.9, "PLATE")] for _ in frames]


def read_plates(*texts):
    shots = [np.zeros((30, 60, 3), np.uint8) for _ in texts]
    reader = PlateReader(FakeText(*[[(t, 0.95)] for t in texts]), WholeImage())
    return reader.read(shots)[0]


def test_plate_vote_ignores_one_bad_frame():
    reading = read_plates("CAB1234", "CAB1234", "CAB1284")
    assert (reading.number, reading.consistent) == ("CAB-1234", True)


def test_plate_frames_that_disagree_are_flagged():
    assert read_plates("CAB1234", "CAB7777").consistent is False


@pytest.mark.parametrize(
    "scene",
    [
        {"stop_line": [[0, 0], [2, 1]]},
        {"permitted_direction": [0, 0]},
        {"signal_roi": [0.5, 0.5, 0.2, 0.9]},
        {"calibration": {"image_points": [[0, 0]] * 4, "world_points": [[0, 0]] * 5}},
        {"unknown_setting": 1},
    ],
)
def test_bad_scenes_are_refused(scene):
    with pytest.raises(ValidationError):
        SceneConfig.model_validate(scene)
