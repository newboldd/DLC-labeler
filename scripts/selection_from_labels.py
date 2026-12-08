#!/usr/bin/env python3
"""Write a subject's target-frame list from labels that already exist.

    python3 scripts/selection_from_labels.py DATA_DIR Con01
    python3 scripts/selection_from_labels.py DATA_DIR Con01 --as Test

A labeled subject in a shared data directory has a record of which
frames were worth labeling -- its ``label_metadata.json`` sidecars say
which frame of which video every labeled image came from -- but no
``selection.json``, which is the file the labeling page reads to know
what to show. Without one the page opens offering to run k-means, as
though nothing had been chosen, on a subject somebody already finished.

This writes that file from the labels.

``--as OTHER`` writes it for a different subject instead, rewriting the
trial names: a copy of ``Con01_R1.mp4`` called ``Test_R1.mp4`` gets the
same target frames with none of the labels, which is what makes a
practice subject out of a finished one.

The file carries trial name and local frame and no global frame
numbers. The app recomputes those when it reads the file, because
global numbering runs across whichever trials the reader happens to
have -- so a selection written here stays correct for somebody holding
one trial of the twelve.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

META_NAME = "label_metadata.json"
SCHEMA = "dlc-labeler-selection/1"


def targets(subject_dir: Path) -> list[tuple[str, int]]:
    """Every (trial stem, local frame) a label was placed on, deduplicated.

    One frame labeled on two cameras is one target, not two: a target is
    a frame, and the page walks its cameras itself.
    """
    rounds = sorted((subject_dir / "labeled-data").glob("*/"))
    found: set[tuple[str, int]] = set()
    for round_dir in rounds:
        meta_path = round_dir / META_NAME
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError) as e:
            print(f"  ! could not read {meta_path}: {e}", file=sys.stderr)
            continue
        for where in meta.values():
            video = where.get("video_file") or ""
            local = where.get("local_frame")
            if video and local is not None:
                found.add((Path(video).stem, int(local)))
    return sorted(found)


def rename_trial(stem: str, old_subject: str, new_subject: str) -> str:
    """``Con01_R1`` -> ``Test_R1``, leaving the trial part alone."""
    if stem == old_subject:
        return new_subject
    if stem.startswith(old_subject + "_"):
        return new_subject + stem[len(old_subject):]
    return stem


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description="Write selection.json from a subject's existing labels.")
    ap.add_argument("data_dir", help="the shared data directory")
    ap.add_argument("subject", help="the labeled subject to read, e.g. Con01")
    ap.add_argument("--as", dest="as_subject", default=None,
                    help="write the selection for this subject instead, "
                         "with trial names rewritten to match")
    ap.add_argument("--cameras", default="OS,OD",
                    help="camera names, in order (default OS,OD)")
    ap.add_argument("--camera-mode", default="stereo",
                    choices=("stereo", "multicam", "single"))
    ap.add_argument("--force", action="store_true",
                    help="overwrite an existing selection.json")
    args = ap.parse_args(argv[1:])

    data_dir = Path(args.data_dir).expanduser()
    source_dir = data_dir / args.subject
    if not source_dir.is_dir():
        print(f"No subject folder at {source_dir}", file=sys.stderr)
        return 2

    pairs = targets(source_dir)
    if not pairs:
        print(f"No labels found under {source_dir / 'labeled-data'}.\n"
              f"Each round folder needs its {META_NAME}; without it an "
              f"image's frame is unknowable.", file=sys.stderr)
        return 1

    target_subject = args.as_subject or args.subject
    out_dir = data_dir / target_subject
    out_path = out_dir / "selection.json"
    if out_path.exists() and not args.force:
        print(f"{out_path} already exists; pass --force to replace it",
              file=sys.stderr)
        return 1

    cameras = [c.strip() for c in args.cameras.split(",") if c.strip()]
    frames = [{"trial_name": rename_trial(stem, args.subject, target_subject),
               "local_frame": local,
               "crops": {c: None for c in cameras}}
              for stem, local in pairs]

    payload = {
        "schema": SCHEMA,
        "subject": target_subject,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "n_pick": len(frames),
        "step": 1,
        "seed": None,
        "cameras": cameras,
        "camera_mode": args.camera_mode,
        "method": "from-existing-labels",
        "notes": [f"Target frames taken from {args.subject}'s labels, not "
                  f"from k-means. Global frame numbers are left out on "
                  f"purpose; the app works them out from the trials it has."],
        "frames": frames,
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=1))

    by_trial: dict[str, int] = {}
    for f in frames:
        by_trial[f["trial_name"]] = by_trial.get(f["trial_name"], 0) + 1
    print(f"Wrote {out_path}")
    print(f"  {len(frames)} target frame(s) across {len(by_trial)} trial(s):")
    for trial, n in sorted(by_trial.items()):
        print(f"    {trial}: {n}")
    if args.as_subject:
        print(f"  trial names rewritten {args.subject}_* -> "
              f"{args.as_subject}_*")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
