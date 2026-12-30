"""The whole engine against a drawn video whose correct answers are known."""

import pytest

from trafficai.anpr import PaddleTextReader, PlateReader
from trafficai.config import ViolationType as V
from trafficai.pipeline import Engine, VideoError
from trafficai.synthetic import DEMO_SCENE, SyntheticDetector, write_video


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    path = tmp_path_factory.mktemp("video") / "demo.mp4"
    write_video(path)
    return Engine(SyntheticDetector(), PlateReader(PaddleTextReader())).process(path, DEMO_SCENE)


def test_finds_exactly_the_planned_violations(result):
    assert sorted((e.type, e.vehicle_type) for e in result.events) == [
        (V.ILLEGAL_PARKING, "TRUCK"),
        (V.OVER_SPEEDING, "CAR"),
        (V.RED_LIGHT, "BUS"),
        (V.WRONG_WAY, "MOTORCYCLE"),
    ]
    assert result.vehicles == {"CAR": 2, "BUS": 1, "MOTORCYCLE": 1, "TRUCK": 1}


def test_speed_is_close_to_the_true_speed(result):
    event = next(e for e in result.events if e.type == V.OVER_SPEEDING)
    assert event.measurements["speed_kmh"] == pytest.approx(72, abs=1.5)


def test_plates(result):
    numbers = {e.type: e.plate.number for e in result.events}
    assert numbers == {
        V.OVER_SPEEDING: "CAB-1234",
        V.RED_LIGHT: "NB-5678",
        V.WRONG_WAY: "BFG-4321",
        V.ILLEGAL_PARKING: None,
    }


def test_every_event_has_pictures_and_a_clip(result):
    for event in result.events:
        kinds = {e.kind for e in event.evidence}
        assert {"FRAME", "ANNOTATED", "VEHICLE", "CLIP"} <= kinds
        assert all(e.data for e in event.evidence)


def test_missing_models_are_reported_not_hidden(result):
    assert result.modules[V.NO_HELMET] == "needs a trained model"
    assert result.modules[V.OVER_SPEEDING] == "active"


def test_rejects_a_file_that_is_not_a_video(tmp_path):
    path = tmp_path / "fake.mp4"
    path.write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 200)
    with pytest.raises(VideoError):
        Engine(SyntheticDetector()).process(path, DEMO_SCENE)
