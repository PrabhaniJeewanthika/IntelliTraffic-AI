"""Command line: `python -m trafficai --help`."""

import argparse
import csv
import json
import sys
from pathlib import Path

from trafficai.anpr import PaddleTextReader, PlateReader
from trafficai.config import SceneConfig
from trafficai.detectors import load_yolo
from trafficai.evaluation import LabelledEvent, score_events
from trafficai.pipeline import Engine
from trafficai.synthetic import DEMO_SCENE, SyntheticDetector, write_video


def _engine(args: argparse.Namespace) -> Engine:
    detector = SyntheticDetector() if args.synthetic else load_yolo(args.weights)
    return Engine(detector, PlateReader(PaddleTextReader()))


def _scene(path: Path | None) -> SceneConfig:
    return SceneConfig.model_validate_json(path.read_text("utf-8")) if path else DEMO_SCENE


def _demo_video(args: argparse.Namespace) -> None:
    write_video(args.output)
    print(f"Wrote {args.output}")


def _process(args: argparse.Namespace) -> None:
    result = _engine(args).process(args.video, _scene(args.scene))
    if args.evidence:
        args.evidence.mkdir(parents=True, exist_ok=True)
        for n, event in enumerate(result.events, 1):
            for item in event.evidence:
                suffix = item.media_type.split("/")[1]
                name = f"{n:03d}-{event.type}-{item.kind.lower()}.{suffix}"
                (args.evidence / name).write_bytes(item.data)
    report = {
        "vehicles": result.vehicles,
        "frames": result.frames_processed,
        "video_seconds": result.video_seconds,
        "processing_seconds": result.processing_seconds,
        "modules": result.modules,
        "models": result.model_info,
        "events": [
            {
                "type": e.type,
                "seconds": e.seconds,
                "vehicle": e.vehicle_type,
                "plate": e.plate.number,
                "plate_confidence": e.plate.confidence,
                "confidence": e.confidence,
                "measurements": e.measurements,
            }
            for e in result.events
        ],
    }
    json.dump(report, sys.stdout, indent=2)
    print()


def _evaluate(args: argparse.Namespace) -> None:
    """The CSV has the columns video, type and seconds; one row per real violation.
    List a video without violations with an empty type."""
    with open(args.labels, newline="", encoding="utf-8") as file:
        rows = list(csv.DictReader(file))
    engine, scene = _engine(args), _scene(args.scene)
    truth = [LabelledEvent(r["video"], r["type"], float(r["seconds"])) for r in rows if r["type"]]
    predicted = []
    for video in dict.fromkeys(r["video"] for r in rows):
        result = engine.process(args.labels.parent / video, scene)
        predicted += [LabelledEvent(video, str(e.type), e.seconds) for e in result.events]
    print(f"{'type':<18}{'TP':>5}{'FP':>5}{'FN':>5}{'precision':>11}{'recall':>9}{'F1':>7}")
    for kind, s in sorted(score_events(truth, predicted, args.tolerance).items()):
        numbers = "".join(
            f"{'-' if v is None else format(v, '.3f'):>{w}}"
            for v, w in ((s.precision, 11), (s.recall, 9), (s.f1, 7))
        )
        print(f"{kind:<18}{s.true_positive:>5}{s.false_positive:>5}{s.false_negative:>5}{numbers}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="trafficai")
    commands = parser.add_subparsers(required=True)

    demo = commands.add_parser("demo-video", help="draw a test video with known violations")
    demo.add_argument("output", type=Path)
    demo.set_defaults(run=_demo_video)

    process = commands.add_parser("process", help="find violations in one video")
    process.add_argument("video", type=Path)
    process.add_argument("--evidence", type=Path, help="folder for pictures and clips")
    process.set_defaults(run=_process)

    evaluate = commands.add_parser("evaluate", help="measure precision and recall")
    evaluate.add_argument("labels", type=Path, help="CSV file next to the videos")
    evaluate.add_argument("--tolerance", type=float, default=2.0, help="seconds")
    evaluate.set_defaults(run=_evaluate)

    for command in (process, evaluate):
        command.add_argument("--scene", type=Path, help="camera scene as JSON")
        model = command.add_mutually_exclusive_group(required=True)
        model.add_argument("--weights", type=Path, help="YOLO model, .onnx or .pt")
        model.add_argument("--synthetic", action="store_true", help="for the demo video only")

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
