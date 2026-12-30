"""Export YOLO weights to ONNX and check that the worker sees the same objects.

    python training/check_export.py yolo11n.pt

Compares PyTorch with the ONNX Runtime detector on a photo that comes with the
ultralytics package.
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

from trafficai.detectors import load_yolo
from trafficai.tracker import iou_matrix


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights")
    args = parser.parse_args()

    from ultralytics import YOLO
    from ultralytics.utils import ASSETS

    model = YOLO(args.weights)
    exported = Path(model.export(format="onnx", dynamic=True, simplify=False))
    image = cv2.imread(str(ASSETS / "bus.jpg"))
    labels = {"bus": "BUS", "person": "PERSON"}
    torch_found = load_yolo(Path(args.weights), labels).detect([image])[0]
    # Two images at once also checks the batch dimension.
    onnx_found = load_yolo(exported, labels).detect([image, image])[1]

    strong = [d for d in torch_found if d.score >= 0.5]
    if not any(d.label == "BUS" for d in strong):
        sys.exit("PyTorch did not find the bus, so there is nothing to compare")
    overlap = iou_matrix(np.array([d.box for d in strong]), np.array([d.box for d in onnx_found]))
    for detection, row in zip(strong, overlap, strict=True):
        match = onnx_found[int(row.argmax())]
        print(
            f"{detection.label:<7} PyTorch {detection.score:.3f}  ONNX {match.score:.3f}  "
            f"overlap {row.max():.3f}"
        )
        if (
            match.label != detection.label
            or row.max() < 0.9
            or abs(match.score - detection.score) > 0.1
        ):
            sys.exit("The exported model gives different results")
    print("Same results:", exported)


if __name__ == "__main__":
    main()
