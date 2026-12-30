"""Pictures and short clips that show a violation."""

import tempfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from trafficai.types import EvidenceFile

_RED = (40, 40, 220)


def jpeg(image: np.ndarray, quality: int = 90) -> bytes:
    ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("could not encode a picture")
    return data.tobytes()


def annotate(
    frame: np.ndarray, box: np.ndarray, others: list[np.ndarray], caption: str
) -> np.ndarray:
    """Mark the vehicle and blur all others: the owner may see this picture."""
    height, width = frame.shape[:2]
    output = frame.copy()
    for other in others:
        x1, y1, x2, y2 = _clip(other, width, height, pad=0.05)
        if x2 - x1 > 4 and y2 - y1 > 4:
            region = output[y1:y2, x1:x2]
            tiny = cv2.resize(region, (8, 8), interpolation=cv2.INTER_AREA)
            output[y1:y2, x1:x2] = cv2.resize(
                tiny, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST
            )
    x1, y1, x2, y2 = _clip(box, width, height)
    output[y1:y2, x1:x2] = frame[y1:y2, x1:x2]
    thickness = max(2, width // 480)
    cv2.rectangle(output, (x1, y1), (x2, y2), _RED, thickness)
    scale = max(0.5, width / 1600)
    (text_w, text_h), _ = cv2.getTextSize(caption, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
    top = max(y1 - text_h - 12, 0)
    left = max(min(x1, width - text_w - 10), 0)
    cv2.rectangle(output, (left, top), (left + text_w + 10, top + text_h + 12), _RED, -1)
    cv2.putText(
        output,
        caption,
        (left + 5, top + text_h + 5),
        cv2.FONT_HERSHEY_SIMPLEX,
        scale,
        (255, 255, 255),
        1,
        cv2.LINE_AA,
    )
    return output


def _clip(box: np.ndarray, width: int, height: int, pad: float = 0.0) -> tuple[int, int, int, int]:
    dx, dy = (box[2] - box[0]) * pad, (box[3] - box[1]) * pad
    return (
        max(int(box[0] - dx), 0),
        max(int(box[1] - dy), 0),
        min(int(box[2] + dx), width),
        min(int(box[3] + dy), height),
    )


@dataclass(slots=True)
class _OpenClip:
    files: list[EvidenceFile]
    started: float
    until: float
    frames: list[bytes] = field(default_factory=list)


class ClipRecorder:
    """Remembers the last seconds of video as small JPEGs, so a clip can start
    before the violation without keeping raw frames in memory."""

    def __init__(self, fps: float, before: float = 2.0, after: float = 1.5, width: int = 854):
        self.fps = fps
        self.after = after
        self.width = width
        self._recent: deque[tuple[float, bytes]] = deque(maxlen=max(int(before * fps), 1))
        self._open: list[_OpenClip] = []

    def add_frame(self, frame: np.ndarray, seconds: float) -> None:
        scale = min(self.width / frame.shape[1], 1.0)
        if scale < 1.0:
            frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        data = jpeg(frame, 80)
        self._recent.append((seconds, data))
        for clip in self._open:
            clip.frames.append(data)
        for clip in [c for c in self._open if seconds >= c.until]:
            self._finish(clip)

    def start(self, files: list[EvidenceFile], seconds: float) -> None:
        """Begin a clip. It is added to `files` when it is complete."""
        first = self._recent[0][0] if self._recent else seconds
        self._open.append(
            _OpenClip(files, first, seconds + self.after, [data for _, data in self._recent])
        )

    def close(self) -> None:
        for clip in list(self._open):
            self._finish(clip)

    def _finish(self, clip: _OpenClip) -> None:
        self._open.remove(clip)
        data = self._encode(clip.frames)
        if data:
            clip.files.append(EvidenceFile("CLIP", "video/webm", data, clip.started))

    def _encode(self, frames: list[bytes]) -> bytes | None:
        """VP8 in WebM: every current browser plays it and OpenCV ships the encoder."""
        if len(frames) < 2:
            return None
        first = cv2.imdecode(np.frombuffer(frames[0], np.uint8), cv2.IMREAD_COLOR)
        height, width = first.shape[0] // 2 * 2, first.shape[1] // 2 * 2
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clip.webm"
            writer = cv2.VideoWriter(
                str(path), cv2.VideoWriter.fourcc(*"VP80"), self.fps, (width, height)
            )
            if not writer.isOpened():
                raise RuntimeError("this OpenCV build cannot write WebM clips")
            for data in frames:
                image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                writer.write(image[:height, :width])
            writer.release()
            return path.read_bytes()
