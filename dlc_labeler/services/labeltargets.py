"""Which frames a subject's existing labels were placed on.

Its own module, and stdlib only, for one reason: both the app and
``scripts/selection_from_labels.py`` need this, and the script is run by
hand against a data folder on a machine that may not have the app's
virtualenv active.  Putting it in ``frameselect`` would make reading a
few JSON files depend on OpenCV, NumPy and scikit-learn.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

LABEL_METADATA = "label_metadata.json"


def targets_from_labels(subject_dir: Path) -> list[tuple[str, int]]:
    """Every (trial stem, local frame) a label was placed on, deduplicated.

    One frame labeled on two cameras is one target, not two: a target is
    a frame, and the page walks its cameras itself.

    ``label_metadata.json`` is the only thing that knows which frame of
    which video an ``img0042.png`` came from -- the CollectedData CSV
    names the image, not the frame -- so a round without it contributes
    nothing, however many labels it holds.
    """
    found: set[tuple[str, int]] = set()
    try:
        rounds = sorted((subject_dir / "labeled-data").iterdir())
    except OSError:
        return []
    for round_dir in rounds:
        meta_path = round_dir / LABEL_METADATA
        if not meta_path.is_file():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except (OSError, ValueError) as e:
            logger.warning("Could not read %s: %s", meta_path, e)
            continue
        if not isinstance(meta, dict):
            continue
        for where in meta.values():
            if not isinstance(where, dict):
                continue
            video = where.get("video_file") or ""
            local = where.get("local_frame")
            if not video or local is None:
                continue
            try:
                found.add((Path(video).stem, int(local)))
            except (TypeError, ValueError):
                continue
    return sorted(found)
