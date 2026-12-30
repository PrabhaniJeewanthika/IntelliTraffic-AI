"""Metrics for the research evaluation.

Predictions and ground truth are matched as events, not frames: the question is
whether each violation was reported once, for the right vehicle, at the right time.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class LabelledEvent:
    video: str
    type: str
    seconds: float


@dataclass(slots=True)
class Score:
    true_positive: int = 0
    false_positive: int = 0
    false_negative: int = 0

    @property
    def precision(self) -> float | None:
        total = self.true_positive + self.false_positive
        return self.true_positive / total if total else None

    @property
    def recall(self) -> float | None:
        total = self.true_positive + self.false_negative
        return self.true_positive / total if total else None

    @property
    def f1(self) -> float | None:
        total = 2 * self.true_positive + self.false_positive + self.false_negative
        return 2 * self.true_positive / total if total else None


def score_events(
    truth: Iterable[LabelledEvent], predicted: Iterable[LabelledEvent], tolerance: float = 2.0
) -> dict[str, Score]:
    """Match each prediction to at most one true event within `tolerance` seconds."""
    scores: dict[str, Score] = defaultdict(Score)
    open_truth: dict[tuple[str, str], list[float]] = defaultdict(list)
    for event in truth:
        open_truth[event.video, event.type].append(event.seconds)
    guesses: dict[tuple[str, str], list[float]] = defaultdict(list)
    for event in predicted:
        guesses[event.video, event.type].append(event.seconds)
    for key in open_truth.keys() | guesses.keys():
        score = scores[key[1]]
        real, found = sorted(open_truth[key]), sorted(guesses[key])
        i = j = 0
        while i < len(real) and j < len(found):
            if abs(real[i] - found[j]) <= tolerance:
                score.true_positive += 1
                i, j = i + 1, j + 1
            elif found[j] < real[i]:
                score.false_positive += 1
                j += 1
            else:
                score.false_negative += 1
                i += 1
        score.false_positive += len(found) - j
        score.false_negative += len(real) - i
    return dict(scores)


def speed_errors(actual: Sequence[float], measured: Sequence[float]) -> dict[str, float]:
    a, m = np.asarray(actual, float), np.asarray(measured, float)
    if a.shape != m.shape or a.size == 0:
        raise ValueError("actual and measured need the same, non-zero length")
    error = m - a
    return {
        "mae_kmh": float(np.abs(error).mean()),
        "rmse_kmh": float(np.sqrt((error**2).mean())),
        "mean_percentage_error": float((np.abs(error) / a).mean() * 100),
        "bias_kmh": float(error.mean()),
    }


def edit_distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def plate_accuracy(pairs: Iterable[tuple[str, str | None]]) -> dict[str, float]:
    """`pairs` holds (true number, number read or None)."""
    pairs = list(pairs)
    if not pairs:
        raise ValueError("no plates to evaluate")
    characters = sum(len(t) for t, _ in pairs)
    errors = sum(min(edit_distance(t, r or ""), len(t)) for t, r in pairs)
    return {
        "exact_plate_accuracy": sum(t == r for t, r in pairs) / len(pairs),
        "character_accuracy": 1 - errors / characters,
        "wrong_plate_rate": sum(r is not None and r != t for t, r in pairs) / len(pairs),
    }
