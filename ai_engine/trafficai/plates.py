"""Sri Lankan registration number parsing. No vision dependencies.

Supported series:
  modern   ABC-1234 / AB-1234, optionally with a province prefix (WP ABC-1234)
  numeric  65-1234 / 300-1234
  Sri      15 SRI 1234

A number is unique without its province, so the canonical form leaves it out.
"""

import re
from dataclasses import dataclass

PROVINCES = ("WP", "CP", "SP", "NP", "EP", "NW", "NC", "UP", "SG")

_MODERN = re.compile(rf"^({'|'.join(PROVINCES)})?([A-Z]{{2,3}})(\d{{4}})$")
_SRI = re.compile(r"^(\d{1,3})SRI(\d{4})$")
_NUMERIC = re.compile(r"^(\d{2,3})(\d{4})$")

_TO_DIGIT = str.maketrans("OQDILZSGBT", "0001125687")
_TO_LETTER = str.maketrans("01258", "OIZSB")


@dataclass(frozen=True, slots=True)
class PlateNumber:
    number: str
    province: str | None = None

    def __str__(self) -> str:
        return f"{self.province} {self.number}" if self.province else self.number


def _match(text: str) -> PlateNumber | None:
    if m := _MODERN.match(text):
        return PlateNumber(f"{m[2]}-{m[3]}", m[1])
    if m := _SRI.match(text):
        return PlateNumber(f"{m[1]} SRI {m[2]}")
    if m := _NUMERIC.match(text):
        return PlateNumber(f"{m[1]}-{m[2]}")
    return None


def parse(text: str) -> PlateNumber | None:
    """Parse a number typed by a person. Never guesses at characters."""
    return _match(re.sub(r"[^A-Z0-9]", "", text.upper()))


def parse_ocr(text: str) -> tuple[PlateNumber | None, int]:
    """Parse OCR output, repairing look-alike characters by position.

    Returns the plate and how many characters were changed, so the caller can
    lower its confidence for repaired readings.
    """
    raw = re.sub(r"[^A-Z0-9]", "", text.upper())
    if exact := _match(raw):
        return exact, 0
    if not 6 <= len(raw) <= 10:
        return None, 0
    head, tail = raw[:-4], raw[-4:].translate(_TO_DIGIT)
    candidates = []
    for new_head in {head.translate(_TO_LETTER), head.translate(_TO_DIGIT)}:
        text = new_head + tail
        if plate := _match(text):
            candidates.append((sum(a != b for a, b in zip(raw, text, strict=True)), text, plate))
    if not candidates:
        return None, 0
    changes, _, plate = min(candidates, key=lambda c: c[:2])
    return (plate, changes) if changes <= 2 else (None, 0)
