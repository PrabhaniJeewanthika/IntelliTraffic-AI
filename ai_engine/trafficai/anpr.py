"""Number plate reading.

Tracking collects the few sharpest pictures of each vehicle. Text recognition,
the slowest step, runs only for vehicles that broke a rule.
"""

import heapq
from collections import defaultdict
from itertools import count
from typing import Protocol

import cv2
import numpy as np

from trafficai.detectors import Detector
from trafficai.plates import parse_ocr
from trafficai.types import PlateReading


class TextReader(Protocol):
    name: str

    def read(self, image: np.ndarray) -> list[tuple[str, float]]: ...


class PaddleTextReader:
    """PaddleOCR's PP-OCR models, run through ONNX Runtime instead of PaddlePaddle."""

    name = "PP-OCR (ONNX Runtime)"

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR

        # The default enlarges the short side to 736 px, which for a wide plate
        # means an image of 4000 px or more. Plates are already enlarged here.
        self._engine = RapidOCR(det_limit_side_len=160, use_cls=False)

    def read(self, image: np.ndarray) -> list[tuple[str, float]]:
        result, _ = self._engine(image)
        lines = [
            (np.asarray(box, dtype=float), text, float(score)) for box, text, score in result or []
        ]
        if not lines:
            return []
        # Motorcycle plates have two rows: read top to bottom, then left to right.
        row_height = max(float(np.median([np.ptp(b[:, 1]) for b, _, _ in lines])), 1.0)
        lines.sort(key=lambda x: (round(x[0][:, 1].mean() / row_height), x[0][:, 0].min()))
        return [(text, score) for _, text, score in lines]


class VehicleShots:
    """Keeps the best `size` pictures of each vehicle: large and in focus."""

    def __init__(self, size: int = 5) -> None:
        self.size = size
        self._shots: dict[int, list] = defaultdict(list)
        self._order = count()  # breaks ties, since arrays cannot be compared

    def add(self, track_id: int, frame: np.ndarray, box: np.ndarray) -> None:
        height, width = frame.shape[:2]
        x1, y1 = max(int(box[0]), 0), max(int(box[1]), 0)
        x2, y2 = min(int(box[2]), width), min(int(box[3]), height)
        if x2 - x1 < 32 or y2 - y1 < 32:
            return
        shots = self._shots[track_id]
        area = (x2 - x1) * (y2 - y1)
        # Sharpness multiplies the area by at most 2, so skip hopeless frames early.
        if len(shots) == self.size and area * 2 <= shots[0][0]:
            return
        crop = frame[y1:y2, x1:x2]
        small = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (160, 160))
        sharpness = float(cv2.Laplacian(small, cv2.CV_64F).var())
        entry = (area * (1 + sharpness / (sharpness + 500)), next(self._order))
        if len(shots) < self.size:
            heapq.heappush(shots, (*entry, crop.copy()))
        elif entry[0] > shots[0][0]:
            heapq.heapreplace(shots, (*entry, crop.copy()))

    def best(self, track_id: int) -> list[np.ndarray]:
        return [s[2] for s in sorted(self._shots.get(track_id, []), key=lambda s: -s[0])]

    def drop(self, track_id: int) -> None:
        self._shots.pop(track_id, None)


class PlateReader:
    def __init__(self, reader: TextReader, plate_detector: Detector | None = None) -> None:
        self.reader = reader
        self.plate_detector = plate_detector

    def read(self, shots: list[np.ndarray]) -> tuple[PlateReading, np.ndarray | None]:
        """Combine readings from several pictures into one answer."""
        votes: dict[str, float] = defaultdict(float)
        best: dict[str, tuple[float, str | None, str, np.ndarray]] = {}
        fallback: tuple[float, str, np.ndarray] | None = None
        for shot in shots:
            for region in self._regions(shot):
                lines = self.reader.read(_enlarge(region))
                if not lines:
                    continue
                text = " ".join(t for t, _ in lines)
                found = self._interpret(lines)
                if found is None:
                    score = float(np.mean([s for _, s in lines]))
                    if fallback is None or score > fallback[0]:
                        fallback = (score, text, region)
                    continue
                number, province, score = found
                votes[number] += score
                if number not in best or score > best[number][0]:
                    best[number] = (score, province, text, region)
                break  # this picture has its answer
        if not votes:
            if fallback is None:
                return PlateReading(), None
            return PlateReading(raw_text=fallback[1][:20], confidence=fallback[0]), fallback[2]
        ranked = sorted(votes, key=votes.__getitem__, reverse=True)
        winner = ranked[0]
        share = votes[winner] / sum(votes.values())
        score, province, text, region = best[winner]
        return (
            PlateReading(
                number=winner,
                province=province,
                raw_text=text[:20],
                confidence=round(score * share, 4),
                consistent=share >= 0.6,
            ),
            region,
        )

    @staticmethod
    def _interpret(lines: list[tuple[str, float]]) -> tuple[str, str | None, float] | None:
        """Try all text together, then neighbouring lines, then single lines."""
        spans = [(0, len(lines))]
        spans += [(i, i + 2) for i in range(len(lines) - 1)]
        spans += [(i, i + 1) for i in range(len(lines))]
        for start, end in spans:
            part = lines[start:end]
            plate, repaired = parse_ocr("".join(t for t, _ in part))
            if plate:
                score = min(s for _, s in part) * 0.9**repaired
                return plate.number, plate.province, score
        return None

    def _regions(self, shot: np.ndarray) -> list[np.ndarray]:
        if self.plate_detector is not None:
            found = sorted(self.plate_detector.detect([shot])[0], key=lambda d: -d.score)
            return [r for d in found[:2] if (r := _pad_crop(shot, d.box)).size]
        return [*find_plate_regions(shot), shot]


def find_plate_regions(image: np.ndarray, limit: int = 3) -> list[np.ndarray]:
    """Plate candidates without a trained model: wide areas full of vertical edges."""
    scale = 400 / image.shape[1]
    small = cv2.resize(
        image,
        None,
        fx=scale,
        fy=scale,
        interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC,
    )
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    edges = cv2.convertScaleAbs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    _, mask = cv2.threshold(edges, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 17), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 9), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    candidates = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if w < 40 or h < 10 or not 1.2 <= w / h <= 7.5:
            continue
        density = cv2.countNonZero(mask[y : y + h, x : x + w]) / (w * h)
        # Plates sit low on a vehicle, so prefer the lower of two equal areas.
        rank = density * w * h * (0.5 + (y + h / 2) / small.shape[0])
        candidates.append((rank, np.array([x, y, x + w, y + h]) / scale))
    candidates.sort(key=lambda c: -c[0])
    return [r for _, box in candidates[:limit] if (r := _pad_crop(image, box)).size]


def _pad_crop(image: np.ndarray, box: np.ndarray, pad: float = 0.12) -> np.ndarray:
    height, width = image.shape[:2]
    x1, y1, x2, y2 = box
    dx, dy = (x2 - x1) * pad, (y2 - y1) * pad * 2
    return image[
        max(int(y1 - dy), 0) : min(int(y2 + dy) + 1, height),
        max(int(x1 - dx), 0) : min(int(x2 + dx) + 1, width),
    ]


def _enlarge(image: np.ndarray, min_height: int = 96, max_side: int = 960) -> np.ndarray:
    """Small plates are enlarged and evened out before reading."""
    height, width = image.shape[:2]
    scale = min(max(min_height / height, 1.0), max_side / max(height, width))
    if scale != 1.0:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lab[:, :, 0] = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(lab[:, :, 0])
    return cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)
