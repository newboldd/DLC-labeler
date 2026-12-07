"""Reading labels somebody else placed.

A collaborator is handed a data directory -- labels, the frame
selections that go with them, MediaPipe output for the same recordings
-- copies it, and points the app at it.  What arrives is
``labeled-data/round1/CollectedData_labels.csv`` on disk; what the
labeling page draws from is ``frame_labels`` in this machine's own
database.  Without something to bridge the two, a folder holding six
hundred carefully placed points opens as an empty subject with a
directory full of PNGs beside it.

Mapped by **video filename and local frame**, never by the global frame
number the sidecar also records.  Global numbering runs across a
subject's trials in order, so it shifts the moment the recipient's video
folder holds a different set of trials than the sender's did -- and a
label silently moved to another frame is worse than one that did not
arrive.

Existing labels always win: everything here is ``INSERT OR IGNORE``, so
importing twice changes nothing and importing over your own work changes
nothing either.
"""
from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

from ..config import get_settings
from .video import build_trial_map

logger = logging.getLogger(__name__)

CSV_NAME = "CollectedData_labels.csv"
META_NAME = "label_metadata.json"


def _read_round(round_dir: Path) -> list[dict]:
    """One labeled-data round, as rows ready to place.

    Columns come from the CSV's own header rather than from this
    machine's bodypart setting: the file is the authority on what it
    contains, and a sender who labeled three bodyparts should not have
    the third silently dropped into the second's column.
    """
    csv_path = round_dir / CSV_NAME
    meta_path = round_dir / META_NAME
    if not csv_path.is_file():
        return []
    if not meta_path.is_file():
        # The images are a running counter -- img0000.png carries no
        # trial, camera or frame -- so this sidecar is the only way back.
        logger.warning("%s has no %s; cannot map its images to frames",
                       round_dir, META_NAME)
        return []

    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, ValueError) as e:
        logger.warning("Could not read %s: %s", meta_path, e)
        return []

    with open(csv_path, newline="") as f:
        rows = list(csv.reader(f))
    if len(rows) < 4:
        return []

    bodypart_row, coord_row = rows[1], rows[2]
    columns = []                        # (index, bodypart, "x"|"y")
    for i in range(3, len(coord_row)):
        bp = bodypart_row[i].strip() if i < len(bodypart_row) else ""
        axis = coord_row[i].strip().lower()
        if bp and axis in ("x", "y"):
            columns.append((i, bp, axis))

    out = []
    for row in rows[3:]:
        if len(row) < 4:
            continue
        img = row[2].strip()
        where = meta.get(img)
        if not where:
            continue
        points: dict[str, list[float]] = {}
        for i, bp, axis in columns:
            raw = row[i].strip() if i < len(row) else ""
            if raw == "":
                continue
            try:
                value = float(raw)
            except ValueError:
                continue
            points.setdefault(bp, [None, None])[0 if axis == "x" else 1] = value
        keypoints = {bp: xy for bp, xy in points.items()
                     if xy[0] is not None and xy[1] is not None}
        if not keypoints:
            continue
        video_file = where.get("video_file") or ""
        local = where.get("local_frame")
        if not video_file or local is None:
            continue
        out.append({
            "trial_name": Path(video_file).stem,
            "local_frame": int(local),
            "side_index": int(where.get("side") or 0),
            "keypoints": keypoints,
        })
    return out


def import_subject_labels(db, subject_id: int, subject_name: str) -> int:
    """Place a subject's on-disk labels into this database.

    Returns how many were added.  Cheap to call on a subject with none:
    it stats one directory and stops.
    """
    settings = get_settings()
    subject_dir = settings.dlc_path / subject_name
    labeled_root = subject_dir / "labeled-data"
    if not labeled_root.is_dir():
        return 0

    rounds = sorted(d for d in labeled_root.iterdir() if d.is_dir())
    found: list[dict] = []
    for round_dir in rounds:
        found.extend(_read_round(round_dir))
    if not found:
        return 0

    # The recipient's own trial numbering, not the sender's: trial_idx
    # and the global frame both depend on which videos are present here.
    # Indexed here, not taken from the sidecar: trial_idx is a position
    # in this machine's trial list, and the sender's list may differ.
    trials = {t["trial_name"]: (i, t)
              for i, t in enumerate(build_trial_map(subject_name))}
    if not trials:
        return 0
    cam_names = settings.camera_names or ["OS", "OD"]

    session_id = _session_for(db, subject_id)
    added = 0
    for row in found:
        hit = trials.get(row["trial_name"])
        if hit is None:
            continue                    # a video this machine does not have
        trial_idx, trial = hit
        frame_num = int(trial["start_frame"]) + row["local_frame"]
        if frame_num > int(trial["end_frame"]):
            continue                    # a longer cut of the same trial
        idx = row["side_index"]
        side = cam_names[idx] if 0 <= idx < len(cam_names) else cam_names[0]
        cur = db.execute(
            """INSERT OR IGNORE INTO frame_labels
                   (session_id, frame_num, trial_idx, side, keypoints)
               VALUES (?, ?, ?, ?, ?)""",
            (session_id, frame_num, trial_idx, side,
             json.dumps(row["keypoints"])),
        )
        added += cur.rowcount or 0
    if added:
        logger.info("Imported %d label(s) for %s from disk", added, subject_name)
    return added


def _session_for(db, subject_id: int) -> int:
    """The session the labeling page will open, created if there is none.

    Same rule the page uses: the active initial session with the most
    labels in it, so imported points land in the session somebody is
    about to look at rather than in one beside it.
    """
    row = db.execute(
        """SELECT ls.id, COUNT(fl.id) AS n
           FROM label_sessions ls
           LEFT JOIN frame_labels fl ON fl.session_id = ls.id
           WHERE ls.subject_id = ? AND ls.session_type = 'initial'
             AND ls.status = 'active'
           GROUP BY ls.id
           ORDER BY n DESC, ls.id DESC
           LIMIT 1""",
        (subject_id,),
    ).fetchone()
    if row:
        return int(row["id"])
    subj = db.execute("SELECT iteration FROM subjects WHERE id = ?",
                      (subject_id,)).fetchone()
    cur = db.execute(
        """INSERT INTO label_sessions (subject_id, iteration, session_type)
           VALUES (?, ?, 'initial')""",
        (subject_id, int(subj["iteration"]) if subj else 1),
    )
    return int(cur.lastrowid)
