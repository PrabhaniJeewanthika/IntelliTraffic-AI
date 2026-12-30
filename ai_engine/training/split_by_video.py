"""Split a YOLO dataset 70/15/15 without mixing frames of one video.

    python training/split_by_video.py dataset/

Expects dataset/images/*.jpg and dataset/labels/*.txt, with file names like
`<video>__<frame>.jpg`. Writes train.txt, val.txt and test.txt. Neighbouring frames
look almost the same, so a random split would leak test images into training.
"""

import argparse
import random
from collections import defaultdict
from pathlib import Path

SHARES = {"train": 0.70, "val": 0.15, "test": 0.15}


def split(videos: dict[str, int], seed: int) -> dict[str, list[str]]:
    """Give each video, largest first, to the set that is furthest below its share."""
    if len(videos) < len(SHARES):
        raise SystemExit("At least three different videos are needed.")
    order = sorted(videos)
    random.Random(seed).shuffle(order)  # noqa: S311 - reproducible, not secret
    order.sort(key=lambda v: -videos[v])
    total = sum(videos.values())
    count = dict.fromkeys(SHARES, 0)
    result: dict[str, list[str]] = {name: [] for name in SHARES}
    for index, video in enumerate(order):
        empty = [n for n in SHARES if not result[n]]
        choices = empty if len(order) - index <= len(empty) else list(SHARES)
        name = max(choices, key=lambda n: SHARES[n] - count[n] / total)
        result[name].append(video)
        count[name] += videos[video]
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    images: dict[str, list[Path]] = defaultdict(list)
    for path in sorted((args.dataset / "images").iterdir()):
        if path.suffix.lower() in {".jpg", ".jpeg", ".png"}:
            if "__" not in path.stem:
                raise SystemExit(f"{path.name}: expected <video>__<frame>")
            images[path.stem.rsplit("__", 1)[0]].append(path)

    for name, videos in split({v: len(p) for v, p in images.items()}, args.seed).items():
        files = [f"./images/{p.name}" for v in sorted(videos) for p in images[v]]
        (args.dataset / f"{name}.txt").write_text("\n".join(files) + "\n", encoding="utf-8")
        print(f"{name}: {len(files)} images from {len(videos)} videos")


if __name__ == "__main__":
    main()
