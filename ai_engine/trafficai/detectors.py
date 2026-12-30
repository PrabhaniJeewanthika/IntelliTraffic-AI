"""Object detectors. The rest of the engine only depends on the `Detector` protocol."""

import ast
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from trafficai.types import Detection

# COCO names plus the names a locally trained model may use.
DEFAULT_LABELS = {
    "car": "CAR",
    "van": "CAR",
    "motorcycle": "MOTORCYCLE",
    "motorbike": "MOTORCYCLE",
    "bus": "BUS",
    "truck": "TRUCK",
    "lorry": "TRUCK",
    "bicycle": "BICYCLE",
    "three-wheeler": "THREE_WHEELER",
    "three_wheeler": "THREE_WHEELER",
    "tuk-tuk": "THREE_WHEELER",
    "auto-rickshaw": "THREE_WHEELER",
}


class Detector(Protocol):
    name: str

    def detect(self, frames: list[np.ndarray]) -> list[list[Detection]]: ...


def _select_labels(names: dict[int, str], wanted: dict[str, str], source: str) -> dict[int, str]:
    labels = {int(i): wanted[n.lower()] for i, n in names.items() if n.lower() in wanted}
    if not labels:
        raise ValueError(f"{source} has none of the expected classes: {sorted(wanted)}")
    return labels


def letterbox(image: np.ndarray, size: tuple[int, int]) -> tuple[np.ndarray, float, int, int]:
    """Fit an image into (height, width) with grey bars, keeping its proportions."""
    height, width = image.shape[:2]
    scale = min(size[0] / height, size[1] / width)
    new_w, new_h = round(width * scale), round(height * scale)
    top, left = (size[0] - new_h) // 2, (size[1] - new_w) // 2
    canvas = np.full((size[0], size[1], 3), 114, np.uint8)
    canvas[top : top + new_h, left : left + new_w] = cv2.resize(image, (new_w, new_h))
    return canvas, scale, left, top


class OnnxYoloDetector:
    """An exported YOLO model on ONNX Runtime. Used for all normal processing:
    faster than PyTorch on a CPU, and PyTorch does not have to be installed."""

    max_iou = 0.6

    def __init__(self, weights: Path, labels: dict[str, str], min_score: float = 0.1) -> None:
        import onnxruntime

        self.name = weights.name
        self._session = onnxruntime.InferenceSession(
            str(weights), providers=onnxruntime.get_available_providers()
        )
        model_input = self._session.get_inputs()[0]
        self._input = model_input.name
        batch, _, height, width = model_input.shape
        self._size = tuple(v if isinstance(v, int) else 640 for v in (height, width))
        self._dynamic_batch = not isinstance(batch, int)
        # Ultralytics writes the class names into the file as a Python dict.
        metadata = self._session.get_modelmeta().custom_metadata_map
        self._labels = _select_labels(
            ast.literal_eval(metadata.get("names", "{}")), labels, weights.name
        )
        self._min_score = min_score

    def detect(self, frames: list[np.ndarray]) -> list[list[Detection]]:
        prepared = [letterbox(frame, self._size) for frame in frames]
        tensor = np.stack([p[0] for p in prepared])[..., ::-1].transpose(0, 3, 1, 2)
        tensor = np.ascontiguousarray(tensor, dtype=np.float32) / 255.0
        groups = [tensor] if self._dynamic_batch else [t[None] for t in tensor]
        output = np.concatenate([self._session.run(None, {self._input: g})[0] for g in groups])
        return [
            decode_yolo(raw, self._labels, self._min_score, self.max_iou, scale, left, top, f.shape)
            for raw, (_, scale, left, top), f in zip(output, prepared, frames, strict=True)
        ]


def decode_yolo(
    raw: np.ndarray,
    labels: dict[int, str],
    min_score: float,
    max_iou: float,
    scale: float,
    left: int,
    top: int,
    shape: tuple[int, ...],
) -> list[Detection]:
    """Turn one image's raw output into boxes in the original image."""
    if raw.shape[-1] == 6:  # models that finish suppression themselves: x1 y1 x2 y2 score class
        boxes, scores, classes = raw[:, :4], raw[:, 4], raw[:, 5].astype(int)
        keep = (scores >= min_score) & np.isin(classes, list(labels))
        boxes, scores, classes = boxes[keep], scores[keep], classes[keep]
    else:  # (4 + classes, anchors): cx cy w h, then one score per class
        indices = np.array(list(labels))
        table = raw[4:][indices]
        best = table.argmax(axis=0)
        scores = table[best, np.arange(table.shape[1])]
        keep = scores >= min_score
        scores, classes = scores[keep], indices[best[keep]]
        cx, cy, w, h = raw[:4, keep]
        boxes = np.column_stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2])
        # Suppression ignores the class: one vehicle must not be both a car and a truck.
        rects = np.column_stack([boxes[:, :2], boxes[:, 2:] - boxes[:, :2]])
        chosen = cv2.dnn.NMSBoxes(rects.tolist(), scores.tolist(), min_score, max_iou)
        chosen = np.asarray(chosen, dtype=int).reshape(-1)
        boxes, scores, classes = boxes[chosen], scores[chosen], classes[chosen]
    boxes = (boxes - (left, top, left, top)) / scale
    boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, shape[1])
    boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, shape[0])
    return [
        Detection(box, float(score), labels[int(index)])
        for box, score, index in zip(boxes, scores, classes, strict=True)
        if box[2] - box[0] >= 1 and box[3] - box[1] >= 1
    ]


class TorchYoloDetector:
    """Ultralytics .pt weights, for checking a model right after training."""

    def __init__(self, weights: Path, labels: dict[str, str], min_score: float = 0.1) -> None:
        from ultralytics import YOLO

        self.name = weights.name
        self._model = YOLO(str(weights), task="detect")
        self._min_score = min_score
        self._labels = _select_labels(self._model.names, labels, weights.name)

    def detect(self, frames: list[np.ndarray]) -> list[list[Detection]]:
        results = self._model.predict(
            frames,
            conf=self._min_score,
            iou=OnnxYoloDetector.max_iou,
            classes=list(self._labels),
            agnostic_nms=True,
            verbose=False,
        )
        return [
            [
                Detection(box, float(score), self._labels[int(index)])
                for box, score, index in zip(
                    r.boxes.xyxy.cpu().numpy(),
                    r.boxes.conf.cpu().numpy(),
                    r.boxes.cls.cpu().numpy(),
                    strict=True,
                )
            ]
            for r in results
        ]


def load_yolo(weights: Path | str, labels: dict[str, str] | None = None) -> Detector:
    path = Path(weights)
    if not path.is_file():
        # Without this check Ultralytics would quietly download a file.
        raise FileNotFoundError(f"Model weights not found: {path}")
    kind = OnnxYoloDetector if path.suffix == ".onnx" else TorchYoloDetector
    return kind(path, DEFAULT_LABELS if labels is None else labels)
