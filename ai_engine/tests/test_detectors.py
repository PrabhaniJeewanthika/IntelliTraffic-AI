import numpy as np
import pytest

from trafficai.detectors import DEFAULT_LABELS, _select_labels, decode_yolo, letterbox, load_yolo

COCO = {0: "person", 2: "car", 7: "truck"}
LABELS = _select_labels(COCO, DEFAULT_LABELS, "test")
SHAPE = (720, 1280, 3)


def raw_output(*anchors):
    """Build a (4 + 8 classes, anchors) YOLO output."""
    raw = np.zeros((12, 100), np.float32)
    for i, (box, index, score) in enumerate(anchors):
        raw[:4, i] = box
        raw[4 + index, i] = score
    return raw


def decode(raw):
    _, scale, left, top = letterbox(np.zeros(SHAPE, np.uint8), (640, 640))
    return decode_yolo(raw, LABELS, 0.1, 0.6, scale, left, top, SHAPE)


def test_boxes_return_to_original_pixels():
    # 1280x720 becomes 640x360 with 140 px bars above and below.
    (found,) = decode(raw_output(((320, 320, 100, 50), 2, 0.9)))
    assert found.label == "CAR"
    np.testing.assert_allclose(found.box, [540, 310, 740, 410])


def test_one_vehicle_is_reported_once_even_with_two_classes():
    found = decode(raw_output(((320, 320, 100, 50), 2, 0.6), ((321, 320, 100, 50), 7, 0.8)))
    assert [d.label for d in found] == ["TRUCK"]


def test_other_classes_and_weak_scores_are_ignored():
    assert decode(raw_output(((320, 320, 9, 9), 0, 0.9), ((100, 300, 50, 50), 2, 0.05))) == []


def test_models_with_built_in_suppression():
    raw = np.array([[270, 295, 370, 345, 0.9, 2], [0, 0, 9, 9, 0.9, 0]], np.float32)
    (found,) = decode(raw)
    np.testing.assert_allclose(found.box, [540, 310, 740, 410])


def test_missing_weights_are_an_error_not_a_download(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_yolo(tmp_path / "yolo11n.pt")


def test_model_without_vehicle_classes_is_refused():
    with pytest.raises(ValueError, match="none of the expected classes"):
        _select_labels({0: "person"}, DEFAULT_LABELS, "test")
