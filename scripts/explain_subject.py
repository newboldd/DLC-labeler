#!/usr/bin/env python3
"""Explain the numbers the Label page shows for a subject.

    python3 scripts/explain_subject.py Con01

Run it with the same DLC_DATA_DIR the app uses, so it reads the same
settings, the same video directory and the same data directory.

The sidebar's "N frames committed to DLC" and the number of columns in
the grid count different things, and when they disagree the reason is
one of three, all of which this prints:

  - **images vs frames.** The sidebar counts rows in the CollectedData
    CSVs: one row per labeled *image*, and a stereo frame labeled on
    both cameras is two images.  A grid column is one frame.
  - **rounds that overlap.** The sidebar sums every round directory.  A
    refinement round that re-labels a frame round1 already had counts
    twice there and once as a target.
  - **frames this copy cannot show.** A target naming a trial whose
    video is not in the video directory, or a frame past the end of the
    trial, is dropped: it could not be labeled and would not be
    exported.  The CSV still counts it.
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dlc_labeler.config import get_settings                    # noqa: E402
from dlc_labeler.services.labeltargets import (                # noqa: E402
    LABEL_METADATA, targets_from_labels)
from dlc_labeler.services.video import build_trial_map         # noqa: E402

CSV_NAME = "CollectedData_labels.csv"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    subject = argv[1]
    settings = get_settings()
    subject_dir = settings.dlc_path / subject
    print(f"data directory : {settings.dlc_path}")
    print(f"subject folder : {subject_dir}")
    if not subject_dir.is_dir():
        print("  !! no such folder")
        return 1

    # ── what the sidebar counts ──────────────────────────────────────
    print("\nlabeled-data, as the sidebar counts it (CSV rows = images):")
    total_rows = 0
    per_round_targets: dict[str, set] = {}
    for round_dir in sorted((subject_dir / "labeled-data").iterdir()):
        if not round_dir.is_dir():
            continue
        csv_path = round_dir / CSV_NAME
        rows = 0
        if csv_path.is_file():
            with open(csv_path, newline="") as f:
                rows = sum(1 for r in csv.reader(f)
                           if len(r) > 3 and r[2].strip())
        images = len(list(round_dir.glob("img*.png")))
        meta_path = round_dir / LABEL_METADATA
        sides: Counter = Counter()
        here: set = set()
        if meta_path.is_file():
            meta = json.loads(meta_path.read_text())
            for where in meta.values():
                sides[where.get("side")] += 1
                video, local = where.get("video_file"), where.get("local_frame")
                if video and local is not None:
                    here.add((Path(video).stem, int(local)))
        per_round_targets[round_dir.name] = here
        total_rows += rows
        print(f"  {round_dir.name:<16} {rows:>5} CSV rows  "
              f"{images:>5} png  {len(here):>5} distinct frames  "
              f"sides={dict(sides) or 'no ' + LABEL_METADATA}")
    print(f"  {'TOTAL':<16} {total_rows:>5}  <- the sidebar's number")

    # ── overlap between rounds ───────────────────────────────────────
    names = list(per_round_targets)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            shared = per_round_targets[a] & per_round_targets[b]
            if shared:
                print(f"\n  {len(shared)} frame(s) are in both {a} and {b}: "
                      f"counted twice above, once in the grid")

    # ── what the grid shows ──────────────────────────────────────────
    pairs = targets_from_labels(subject_dir)
    print(f"\ndistinct frames across all rounds: {len(pairs)}")

    trials = {t["trial_name"]: t for t in build_trial_map(subject)}
    print(f"trials this copy has: {', '.join(trials) or 'none'}")

    missing: Counter = Counter()
    out_of_range = 0
    kept = 0
    for stem, local in pairs:
        trial = trials.get(stem)
        if trial is None:
            missing[stem] += 1
        elif local < 0 or local >= int(trial["frame_count"]):
            out_of_range += 1
        else:
            kept += 1

    for stem, n in sorted(missing.items()):
        print(f"  dropped {n:>4} frame(s): no video for trial {stem}")
    if out_of_range:
        print(f"  dropped {out_of_range:>4} frame(s): past the end of "
              f"their trial")
    print(f"\ngrid columns: {kept}")
    print(f"grid cells:   {kept} x (bodyparts) — one row per bodypart")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
