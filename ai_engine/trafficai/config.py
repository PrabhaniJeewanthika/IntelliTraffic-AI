"""Camera scene description shared by the web API and the detection engine.

All image coordinates are normalised to 0..1 so a scene keeps working when the
video resolution changes. World coordinates are metres on the road surface.
"""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Unit = Annotated[float, Field(ge=0.0, le=1.0)]
Point = tuple[Unit, Unit]
WorldPoint = tuple[float, float]
Line = tuple[Point, Point]
Polygon = Annotated[list[Point], Field(min_length=3, max_length=32)]


class ViolationType(StrEnum):
    OVER_SPEEDING = "OVER_SPEEDING"
    RED_LIGHT = "RED_LIGHT"
    WRONG_WAY = "WRONG_WAY"
    NO_HELMET = "NO_HELMET"
    NO_SEAT_BELT = "NO_SEAT_BELT"
    ILLEGAL_PARKING = "ILLEGAL_PARKING"
    PHONE_USE = "PHONE_USE"
    LANE_VIOLATION = "LANE_VIOLATION"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Calibration(_Strict):
    """Pairs of matching points used to map the image onto the road plane."""

    image_points: Annotated[list[Point], Field(min_length=4, max_length=32)]
    world_points: Annotated[list[WorldPoint], Field(min_length=4, max_length=32)]

    @model_validator(mode="after")
    def _same_length(self) -> "Calibration":
        if len(self.image_points) != len(self.world_points):
            raise ValueError("image_points and world_points must have the same length")
        return self


class SceneConfig(_Strict):
    calibration: Calibration | None = None
    speed_limit_kmh: Annotated[float, Field(gt=0, le=200)] | None = None
    speed_tolerance_kmh: Annotated[float, Field(ge=0, le=30)] = 5.0

    stop_line: Line | None = None
    signal_roi: tuple[Unit, Unit, Unit, Unit] | None = None
    red_grace_seconds: Annotated[float, Field(ge=0, le=3)] = 0.3

    permitted_direction: tuple[float, float] | None = None

    no_parking_zones: Annotated[list[Polygon], Field(max_length=16)] = []
    parking_seconds: Annotated[float, Field(gt=0, le=3600)] = 60.0

    solid_lane_lines: Annotated[list[Line], Field(max_length=16)] = []

    enabled: list[ViolationType] = list(ViolationType)

    @model_validator(mode="after")
    def _consistent(self) -> "SceneConfig":
        if self.permitted_direction is not None and self.permitted_direction == (0, 0):
            raise ValueError("permitted_direction cannot be a zero vector")
        if self.signal_roi is not None:
            x1, y1, x2, y2 = self.signal_roi
            if x2 <= x1 or y2 <= y1:
                raise ValueError("signal_roi must be (left, top, right, bottom)")
        return self
