# The shareable data folder

What to assemble, so a collaborator can copy one folder, press **Set
data dir** in DLC Labeler, and see existing labels, frame selections and
MediaPipe landmarks for the recordings they already have.

Everything here was read off the app's own code, not inferred. Where a
rule looks arbitrary, it is because something in the app matches on it
literally.

## The tree

```
dlc-labeler-data/                      <- zip and send this folder
└── Con01/                             <- one per subject
    ├── selection.json                 <- the k-means frame picks
    ├── Con01_R1/                      <- one per trial VIDEO
    │   └── mediapipe.npz
    ├── Con01_R2/
    │   └── mediapipe.npz
    ├── labeled-data/
    │   └── round1/
    │       ├── CollectedData_labels.csv
    │       ├── label_metadata.json
    │       └── img0000.png …
    └── config.yaml                    <- optional
```

## Three things that are easy to get wrong

**1. The trial folder is the whole video stem, not the trial.** For
`Con01_R1.mp4` it is `Con01/Con01_R1/`, never `Con01/R1/`. The app asks
for landmarks by the video's stem, so a bare trial name is silently
invisible: no error, the subject simply labels un-aimed. (This is
exactly how the repo's own test fixture was wrong.)

**2. The npz has to be called `mediapipe.npz`.** Frame selection will
also take `mediapipe_combined.npz`, `mediapipe_reverse.npz`,
`mediapipe_static.npz` or `mediapipe_cropped.npz`, in that order of
preference — but the Label page's overlay and its aperture trace read
`mediapipe.npz` and nothing else. So if the best pass for a trial is the
combined or reverse one, **copy it to `mediapipe.npz`** (keep the
original beside it if you like).

**3. `label_metadata.json` is not optional.** The training images are
named `img0000.png`, `img0001.png`, … — a running counter that carries
no trial, camera or frame. That sidecar is the only thing mapping an
image back to a frame, so without it the CSV cannot be re-imported.

## mediapipe.npz

Movement Tracker's output is already in the right shape. **Copy the
files unchanged** — do not re-slice or re-index them.

| key | shape | notes |
|---|---|---|
| `OS_landmarks` | `(n, 21, 2)` float | **required**, first camera |
| `OD_landmarks` | `(n, 21, 2)` float | **required**, second camera |

- The key names are matched literally. They stay `OS_`/`OD_` whatever
  the cameras are called in settings; camera *order* is what they mean.
- `n` is that trial's frame count, indexed from **local frame 0** — the
  first frame of that trial's own video. Movement Tracker already slices
  per trial before saving.
- Coordinates are pixels in **one camera half**. A stereo file is split
  at the midline before anything is stored, so x is measured from the
  left edge of that half, not of the file.
- `NaN` for frames with no hand. Gaps are expected and fine.
- MediaPipe's own 21-landmark order; thumb tip is 4, index tip 8.
- Movement Tracker's extra keys (`OS_all_tracks`, `OD_all_tracks`,
  `confidence_OS`, `confidence_OD`, `distances`, `start_frame`,
  `total_frames`) are ignored but harmless — leave them in. The app does
  **not** read the npz's `start_frame`; it works out the global offset
  itself from the video lengths.
- A `<stem>.params.json` sidecar, if present, can come along.

## selection.json

One per subject, at `{Subject}/selection.json`. Written by the app, so
the honest instruction is to copy the existing file rather than
synthesise one.

**Optional for a subject that already has labels.** When the file is
missing, the app derives the target frames from the `label_metadata.json`
sidecars under `labeled-data/` — the frames somebody labeled are the
frames that were chosen — so a finished subject opens for review with no
`selection.json` at all. You need one only to aim a subject that has *no*
labels yet at a particular set of frames; `scripts/selection_from_labels.py`
writes it, and `--as OTHER` points the same frames at a copy of the video
under another subject name.

Schema `dlc-labeler-selection/1`:

```json
{
  "schema": "dlc-labeler-selection/1",
  "subject": "Con01",
  "n_pick": 30,
  "cameras": ["OS", "OD"],
  "camera_mode": "stereo",
  "method": "deeplabcut-kmeans-on-mediapipe-crop",
  "frames": [
    {"global_frame": 55, "local_frame": 55, "trial_idx": 0,
     "trial_name": "Con01_R1", "crops": {"OS": [x, y, side], "OD": null}}
  ]
}
```

`trial_name` is the video stem again. **`global_frame` is numbered
across all of a subject's trials in order**, so it shifts if the
recipient's video folder holds a different set of trials for that
subject. Ship a subject's whole trial set, or expect the selection to
point at the wrong frames.

## CollectedData_labels.csv

At `{Subject}/labeled-data/{round}/`, in DLC's multi-header format, with
the images beside it:

```csv
scorer,,,labels,labels,labels,labels
bodyparts,,,thumb,thumb,index,index
coords,,,x,y,x,y
labeled-data,round1,img0000.png,612.5,330.1,640.2,351.8
```

- The scorer must match the app's `dlc_scorer` setting — **`labels`** by
  default. The bodyparts and their order must match its `bodyparts`
  setting — **`thumb,index`** by default.
- Two columns per bodypart, `x` then `y`. Blank cells for a point that
  was never placed.
- Column 1 is literally `labeled-data`, column 2 the round folder's
  name, column 3 the image filename.
- Coordinates are camera-half pixels, same frame of reference as the
  npz.
- One image is **one camera at one frame**, so a stereo frame labeled on
  both cameras is two rows.

### label_metadata.json

Beside the CSV, mapping each image to where it came from:

```json
{
  "img0000.png": {
    "frame_num": 55, "local_frame": 55,
    "video_file": "Con01_R1.mp4", "trial_idx": 0, "side": 0
  }
}
```

`side` is the camera index (0 = first camera, OS). `local_frame` and
`video_file` are what survive a different trial set; `frame_num` is the
global number and does not.

## Leave out

- **The videos.** They are a separate folder the collaborator points at
  with **Set video dir**.
- **`dlc_app.db`** and **`settings.json`** — per-install, and shipping
  them overwrites the recipient's own configuration.
- QC overlay images, if the round folder has a `qc/` subfolder. Harmless
  but large.

## Camera calibration

Not yet part of this folder. Today the app reads
`camera_assignments.yaml` and the calibration YAMLs from a `calibration/`
folder in the app's own data directory, assigned **per subject**. Send
those separately for now; per-video assignment inside this folder is
being added.

## Checks worth running before you send

```bash
# every trial folder is a video stem that exists
ls Con01/                              # Con01_R1, Con01_R2, …, not R1, R2
# every trial folder has the file the Label page reads
find . -name 'mediapipe.npz' | wc -l
# every round folder has its sidecar
find . -path '*/labeled-data/*' -name 'label_metadata.json' | wc -l
# the keys and shapes are what the app expects
python3 -c "
import numpy as np, glob
for f in glob.glob('*/*/mediapipe.npz'):
    d = np.load(f)
    ok = all(k in d.files for k in ('OS_landmarks','OD_landmarks'))
    print(('ok ' if ok else 'BAD'), f, [d[k].shape for k in d.files if k.endswith('_landmarks')])
"
```
