import pytest

from trafficai.plates import parse, parse_ocr


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("WP ABC-1234", "WP ABC-1234"),
        ("wp abc 1234", "WP ABC-1234"),
        ("KX-9087", "KX-9087"),
        ("WP KX 9087", "WP KX-9087"),
        ("65-1234", "65-1234"),
        ("15 SRI 1234", "15 SRI 1234"),
    ],
)
def test_valid_numbers(text, expected):
    assert str(parse(text)) == expected


@pytest.mark.parametrize("text", ["", "ABCD-1234", "XX ABC-1234", "ABC-123", "ABC-12345", "A-1234"])
def test_invalid_numbers(text):
    assert parse(text) is None


def test_typed_numbers_are_never_repaired():
    assert parse("CAB-I234") is None


@pytest.mark.parametrize(
    ("text", "number", "repairs"),
    [("CAB1234", "CAB-1234", 0), ("CA81234", "CAB-1234", 1), ("CABI2S4", "CAB-1254", 2)],
)
def test_ocr_repairs(text, number, repairs):
    plate, changed = parse_ocr(text)
    assert plate is not None
    assert (plate.number, changed) == (number, repairs)


def test_too_many_repairs_are_refused():
    assert parse_ocr("0A8IZS4") == (None, 0)
