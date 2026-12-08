# DLC Labeler

A web app for labeling stereo video for DeepLabCut.

**It labels frames and nothing else.** It does not run MediaPipe and it
does not run DeepLabCut. It reads the MediaPipe landmarks
[Movement Tracker](https://github.com/newboldd/movement-tracker) already
wrote, uses them to put every point you need to place under your cursor,
and writes a DeepLabCut training set. Training, inference, correcting
predictions and refining happen elsewhere, against the project it
produces.

That narrowness is the point: the install is small, there is one page to
learn, and the slow part of making a training set — finding the frames
and the points — is what the app is for.

## Install

**macOS** — double-click **DLC Labeler.app**. **Windows** — double-click
**run.bat** once; after that use the **DLC Labeler** shortcut it puts on
your desktop. **Linux** — `./setup.sh`.

The first run installs what it needs. That part takes a few minutes and
happens in a terminal window, because watching an install is better than
watching nothing, and because if it fails that window is where it says
so. Nothing else happens in a terminal.

## Running it

It opens in a window of its own, with the app's icon, and you close it
the way you close anything else — no terminal to keep open, no Ctrl+C,
no browser tab that looks like it belongs to something else.

Closing the window stops the app. Opening it again starts it again; if
it is already running, you get another window on the same app rather
than a second copy.

A terminal still appears when there is something to read: the first
install, and a start that failed, which opens a window with the log in
it.

On macOS, drag **DLC Labeler.app** to the Dock to keep it there. On
Windows, right-click the desktop shortcut and choose **Pin to taskbar**;
**make_shortcut.bat** rewrites that shortcut if it ever goes missing.

If you would rather have the console — to watch the server, or because
something is wrong — `./setup.sh` and `run.bat` still work exactly as
they always did, and open the app in your normal browser.

### Where the data goes

Videos, DLC projects, the database and labeling packages live in a data
directory outside the code, so updating the app never touches the data.
It defaults to `data/` next to the app; point it somewhere else with a
`.env` file:

```
DLC_DATA_DIR=~/data/dlc-labeler
```

or from **Settings → Data directory**. An existing `MT_DATA_DIR` is read
too, so a machine already set up for Movement Tracker finds the same
data with no reconfiguration — the two apps share the layout and the
`dlc_app.db` schema deliberately.

```
~/data/dlc-labeler/
├── dlc_app.db              # subjects, sessions, labels
├── settings.json
├── videos/                 # {Subject}_{Trial}.mp4 (or .mov, .avi)
│   └── deidentified/       # face-blurred copies, used when present
├── calibration/            # stereo calibration YAML + camera_assignments
├── packages/               # folders of frames, sent out and received back
└── dlc/
    └── {Subject}/
        ├── config.yaml
        ├── selection.json          # the frames k-means chose
        ├── labeled-data/round1/    # training images + CollectedData
        └── {Subject}_{Trial}/      # MediaPipe landmarks, read not written
```

## Running alongside Movement Tracker

The two apps are built to coexist, and this one depends on the other
having run: MediaPipe landmarks come from Movement Tracker.

Install this one in its own folder — a separate clone or unzip — and it
gets its own `.venv`. The Python package is `dlc_labeler`, not
`movement_tracker`, so nothing collides.

**Which data directory.** By default this app reuses Movement Tracker's:
it reads `MT_DATA_DIR` and `~/.movement_tracker/data_dir` as fallbacks,
so it opens the same subjects, videos and MediaPipe output with no
setup. That is usually what you want. To keep them apart, put a `.env`
next to `setup.sh`, or set it from **Settings → Data directory**.

**Whether they run at the same time.** They can. This app has no job
queue and runs nothing in the background except its own frame selection,
so it will never pick up or interfere with Movement Tracker's work. It
shares `frame_labels`, `labeled-data/` and `settings.json`, so a frame
labeled here is a frame labeled there, and changing camera names or
bodyparts in one changes them in the other.

**The port.** Both default to 8080. Neither launcher will kill the
other: if the port is held by anything that is not this app, it moves up
to the next free one, says so, and opens the browser on the port it
actually started on. Pin a port with `DLC_PORT=8081` in `.env`.

## Getting a subject onto the screen

Point the app at the videos — **Settings → Project → Video directory**,
which takes a folder that already exists and leaves the files where they
are — then press **Sync from disk** on the Subjects page. Nothing else
registers a subject; the filename is the record.

Name the trial videos `{Subject}_{Trial}` — `Con01_R1.mp4`,
`MSA03_L2.mov` — in `.mp4`, `.mov` or `.avi`. A trial is letters then
optional digits, so `R1` and `L2` work and `2R` does not, and a file
that does not match is skipped in silence. One trailing word is read as
a camera for multicam rigs (`Con01_L1_OS.mp4`), which is why
`Con01_R1_take2.mp4` registers as a camera called `take2` rather than a
trial of its own.

Stereo recordings are one side-by-side file per trial, split at the
midline into the two cameras (OS first, OD second, configurable in
Settings). One file per camera (`multicam`) and single-camera recordings
also work; set the layout per subject.

## Labeling

Open a subject on the Label page. The first time, it picks the frames.

**Choosing the frames.** This runs DeepLabCut's own k-means frame
selector — MiniBatchKMeans over mean-centred 30px greyscale frames, one
random frame per cluster — but without DeepLabCut installed, over the
whole subject rather than one video at a time, and on the MediaPipe hand
crop from each camera rather than the whole frame. That last one
matters: squeezed to 30px wide, a 1920px camera half leaves the hand
about two pixels, so whole-frame clusters sort by arm position and
lighting. Cropping to the hand first makes them sort by hand posture,
which is what a labeling set should span. Where MediaPipe has nothing,
the whole frame stands in. The result is saved to
`dlc/{Subject}/selection.json`, so it only runs once.

**Placing the points.** `S` takes you to the next point nobody has
placed, on the right frame and camera, zoomed on MediaPipe's guess at
that exact point — close enough that placing it is one click. Points go
thumb then index, each on both cameras in turn, so the pairing you can
check by eye comes back to back.

Placing a point does not move you on, so you can look at what you just
placed. Tick **advance automatically** if you would rather it did; the
choice is remembered.

That walk is a suggestion, not a rail. What a click places follows the
view: switch camera (`E`) and you are placing on that camera, step to
another selected frame (`↑` `↓`) and you are placing on that frame, and
a second click on a frame that already has its thumb places its index.
The grid follows what you placed rather than what you are about to
place, so the thumb stays lit until the click that moves on to the
index — and there is never a target to set first.

The one thing refused is a frame outside the selection. Only selected
frames are exported, so a label on a neighbour would never be written
out but would still look placed. Stepping to neighbouring frames to see
how the point moves is still expected: the view gets an orange border
and a **Back to target** button (`A`) whenever you are on a frame that
cannot be labeled, and going back keeps your zoom and pan so the
comparison survives the trip.

The grid under the video is one row per finger and one column per
selected frame, so what is left is one glance. A cell covers both
cameras: yellow when one of them is placed, green when both are. Click
one to jump to whichever camera still needs it. The thumb-index trace stays visible, because whether a frame is
worth labeling often shows up there first. **MediaPipe landmarks** in
the sidebar draws the hand over the frame; the zoom uses the landmarks
either way.

Labels are saved the moment you place, move or remove one, so there is
no save button and nothing to lose. **Export for DLC training** is the
one extra step: it writes every labeled frame into
`labeled-data/round{N}/` with a CollectedData CSV and a `config.yaml`,
which is a valid DeepLabCut project. Point DeepLabCut at it to train.

### Distances

With a stereo calibration for the subject, the thumb-index aperture
under the video is triangulated and reported in millimetres. Without one
the app reports the distance in pixels. The camera you have not labeled
yet falls back to MediaPipe, so the number means something before a
frame is finished.

Point Settings at a calibration YAML, and map subjects to cameras with a
`camera_assignments.yaml` in the data directory's `calibration/` folder.

## Labeling packages

A *package* is a self-contained folder of frames — images, the crop
geometry that puts the labels back, and instructions — that someone can
label without the videos and without MediaPipe.

There is no button for writing one. Handing over the data directory
itself is the route these instructions take, because a package carries
neither the calibration nor the MediaPipe landmarks: no stereo
distances, and no pre-aimed zoom. `POST /api/packages/export` still
writes one for the case where the videos genuinely cannot travel.

```
Con01_label_20260408/
├── package.json        what this is, which subject, how it was selected
├── README.txt          instructions for whoever receives it
├── frames.csv          one row per image, with its crop and source frame
├── frames/
│   └── Con01_R1_OS/
│       └── img0042.png
└── labels/             filled in as they label
```

**To label one**, install this app, drop the folder into the data
directory under `packages/`, and reload the Subjects page — it appears
as a subject and opens on the Label page like any other. Labels save
into `labels/labels.csv` inside the folder as they go, so sending the
whole folder back is all there is to it.

**To bring one home**, drop the returned folder into `packages/`,
reload the Subjects page, and press **Import labels** on its row. Each image's labels are
mapped back through its crop offset onto the original video frame and
merged into the subject's labeling session. It always runs a dry pass
first and tells you how many frames will land, how many images never
came back, and which frames are already labeled differently — those are
left alone unless you say otherwise. Importing the same package twice
does nothing the second time.

## Changing the icon

The app ships with one, and it is the one thing that tells it apart from
Movement Tracker at a glance — in the Dock, on the taskbar and in the
browser tab. To use your own picture:

```bash
python3 scripts/make_icon.py my-artwork.png          # needs: pip install pillow
python3 scripts/make_icon.py my-artwork.png --cut    # artwork on a white page
```

It writes all three shapes from the one file: `icon.ico` for Windows,
`DLC Labeler.app/Contents/Resources/icon.icns` for the Dock, and
`dlc_labeler/static/icon.png` for the browser tab. Square artwork at
1024px is ideal; anything else is trimmed of its empty margins and
centred on a square.

`--cut` is for artwork that arrives on an opaque white or black page: it
clears the page by flooding in from the border, so white *inside* the
drawing stays white. Artwork that already has a transparent background
needs nothing.

On Windows, run `make_shortcut.bat` afterwards so the shortcut takes the
new picture. On macOS the Finder caches icons, so if the Dock still
shows the old one, log out and back in.

## Updating

The **Update** button in the header pulls the latest version and
restarts the app if the code changed. It only appears on a git checkout
with a remote — if you installed by downloading a zip, download it again
to update.

It fast-forwards and nothing else: it never merges, never rewrites
history, and never discards local work. Uncommitted changes to the app's
own files stop it, with the files named. A copy with commits the remote
does not have is reported rather than merged.

If the update only touches pages or styles the browser just reloads. If
it touches Python, the server restarts.

## Keyboard

| | |
|---|---|
| `S` | next unlabeled point |
| `A` | back to the target frame |
| `←` `→` | previous / next frame (`Shift` for 10) |
| `↑` `↓` | previous / next selected frame |
| `Space` | play / pause |
| `E` | switch camera |
| `Ctrl/⌘ Z` | undo — jumps to the frame it changed |

## Requirements

Python 3.9 or newer. Nothing here caps the upper end: this app does not
import `mediapipe`, which is what used to hold it at 3.12.

No GPU, and no DeepLabCut.

## License

BUSL-1.1 — see [LICENSE](LICENSE).
