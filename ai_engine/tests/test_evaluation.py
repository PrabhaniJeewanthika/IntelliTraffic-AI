import pytest

from trafficai.evaluation import LabelledEvent, plate_accuracy, score_events, speed_errors


def test_events_match_once_and_in_time():
    truth = [LabelledEvent("a", "RED_LIGHT", 5), LabelledEvent("a", "RED_LIGHT", 20)]
    found = [LabelledEvent("a", "RED_LIGHT", t) for t in (5.5, 6.0, 40)]
    score = score_events(truth, found)["RED_LIGHT"]
    assert (score.true_positive, score.false_positive, score.false_negative) == (1, 2, 1)
    assert score.precision == pytest.approx(1 / 3)
    assert score.recall == 0.5


def test_events_in_other_videos_do_not_match():
    score = score_events([LabelledEvent("a", "X", 1)], [LabelledEvent("b", "X", 1)])["X"]
    assert (score.true_positive, score.false_positive, score.false_negative) == (0, 1, 1)


def test_speed_errors():
    errors = speed_errors([50, 100], [53, 96])
    assert errors["mae_kmh"] == 3.5
    assert errors["rmse_kmh"] == pytest.approx(12.5**0.5)
    assert errors["mean_percentage_error"] == pytest.approx(5)


def test_plate_accuracy():
    result = plate_accuracy([("CAB-1234", "CAB-1234"), ("CAB-1234", "CAB-1284"), ("KX-9087", None)])
    assert result["exact_plate_accuracy"] == pytest.approx(1 / 3)
    assert result["wrong_plate_rate"] == pytest.approx(1 / 3)
    assert result["character_accuracy"] == pytest.approx(1 - 8 / 23)
