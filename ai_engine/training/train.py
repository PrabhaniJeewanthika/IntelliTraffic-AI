"""Train a YOLO model and export it to ONNX for the worker.

    python training/train.py helmet.yaml --name helmet --epochs 80

The dataset file uses the Ultralytics format. Run it on a machine with a GPU, for
example Google Colab. Prepare the split with split_by_video.py first.
"""

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="dataset YAML with train, val and test")
    parser.add_argument("--name", required=True)
    parser.add_argument("--base", default="yolo11n.pt", help="weights to start from")
    parser.add_argument("--epochs", type=int, default=80)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    from ultralytics import YOLO

    model = YOLO(args.base)
    model.train(
        data=str(args.data),
        name=args.name,
        epochs=args.epochs,
        imgsz=args.image_size,
        seed=args.seed,
        deterministic=True,
        patience=20,
    )
    # The test split was never used for training or for choosing the best epoch.
    metrics = model.val(data=str(args.data), split="test", plots=True)
    print(f"test mAP50 {metrics.box.map50:.3f}, mAP50-95 {metrics.box.map:.3f}")
    print("model for the worker:", model.export(format="onnx", dynamic=True, simplify=False))


if __name__ == "__main__":
    main()
