import random
from itertools import permutations

import numpy as np

from trafficai.tracker import ByteTracker, assign
from trafficai.types import Detection


def det(x, y=100.0, score=0.9, label="CAR"):
    return Detection(np.array([x, y, x + 80.0, y + 50.0]), score, label)


def test_assignment_matches_brute_force():
    rng = random.Random(7)
    for _ in range(200):
        rows, columns = rng.randint(1, 5), rng.randint(1, 5)
        cost = np.array([[rng.random() for _ in range(columns)] for _ in range(rows)])
        pairs = assign(cost)
        assert len(pairs) == min(rows, columns)
        wide = cost if rows <= columns else cost.T
        best = min(
            sum(wide[i, c] for i, c in enumerate(p))
            for p in permutations(range(wide.shape[1]), wide.shape[0])
        )
        assert np.isclose(sum(cost[r, c] for r, c in pairs), best)


def test_ids_stay_with_vehicles_that_pass_each_other():
    tracker = ByteTracker()
    for i in range(40):
        tracks = tracker.update([det(20 * i, 100), det(800 - 20 * i, 130)], i / 12)
    assert len(tracks) == 2
    right_mover = min(tracks, key=lambda t: t.id)
    assert right_mover.box[0] == 20 * 39


def test_weak_detections_keep_a_hidden_vehicle_alive():
    tracker = ByteTracker()
    for i in range(10):
        tracks = tracker.update([det(10 * i)], i / 12)
    first_id = tracks[0].id
    for i in range(10, 16):
        tracks = tracker.update([det(10 * i, score=0.2)], i / 12)
    assert [t.id for t in tracks] == [first_id]


def test_weak_detections_never_start_a_track():
    tracker = ByteTracker()
    for i in range(10):
        assert tracker.update([det(10 * i, score=0.3)], i / 12) == []


def test_a_single_flicker_is_not_reported():
    tracker = ByteTracker()
    assert tracker.update([det(0)], 0.0) == []
    assert tracker.update([], 0.1) == []
    assert tracker.tracks == []


def test_label_is_decided_by_most_of_the_evidence():
    tracker = ByteTracker()
    for i in range(10):
        label = "TRUCK" if i == 9 else "CAR"
        tracks = tracker.update([det(10 * i, label=label)], i / 12)
    assert tracks[0].label == "CAR"
