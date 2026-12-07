#!/usr/bin/env python3
"""Turn a PNG into this app's icon, in the three shapes it is asked for.

    python3 scripts/make_icon.py ARTWORK.png [--cut] [--keep-margins]

Writes, from one picture:

    icon.ico                                   Windows: the shortcut, the
                                               taskbar button and the
                                               browser tab (16 to 256,
                                               one image per size)
    DLC Labeler.app/Contents/Resources/icon.icns   macOS: the Dock and
                                                   Finder
    dlc_labeler/static/icon.png                the browser tab, and Linux

Then re-make the Windows shortcut so it picks the new picture up:
``make_shortcut.bat``.  On macOS, Finder caches a bundle's icon by its
modification time, so the script touches the .app; if the Dock still
shows the old one, log out and back in.

Three things it does to the artwork, and why.

**Square, because an icon file holds a square.** A picture that is not
square would otherwise be squashed into one.  The transparent margins
are trimmed off first and the rest is centred on a square canvas, so the
drawing fills the icon instead of sitting in a corner of its old frame.
``--keep-margins`` leaves the framing exactly as it came.

**The page comes off, with --cut.** Artwork exported from a drawing
program often arrives on an opaque white or black page, and an icon with
a page is a sticker: a white square on a dark Dock.  ``--cut`` floods
inwards from the border and clears whatever matches it, stopping where
the drawing starts -- so white *inside* the drawing stays, because what
tells the two apart is reach, not colour.  Artwork that already has
transparency needs none of this.

**Every size is reduced from the original, with the colours
premultiplied.** Shrinking an image with transparency blends each
channel on its own, which mixes whatever colour is stored in the
see-through pixels into everything near an edge -- usually a white
halo.  Multiplying the colours by their own transparency first, and
dividing it back out after, is the one way a downscale cannot smuggle
the background back in.  And Windows draws the size it asked for and
stretches the nearest when it is missing, so every size a scaled display
asks for is in the .ico, each reduced from the artwork rather than from
another reduction.

Needs Pillow:  pip install pillow
"""
from __future__ import annotations

import sys
from collections import deque
from pathlib import Path

try:
    import numpy as np
    from PIL import Image
except ImportError as e:                                  # pragma: no cover
    print(f"This script needs numpy and Pillow ({e}).\n"
          f"  pip install pillow numpy", file=sys.stderr)
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parent.parent

# What Windows asks for: the usual sizes, plus the ones a display at 125%
# or 150% scaling wants, so nothing is drawn stretched.
ICO_SIZES = [16, 20, 24, 32, 40, 48, 64, 96, 128, 256]
PAGE_TOLERANCE = 12          # how far a pixel may differ and still be page


def cut_page(image: Image.Image) -> Image.Image:
    """Clear the background by flooding inwards from the border.

    Reach, not colour, is what separates a page from the drawing on it:
    the page touches the edge of the picture and the drawing does not.
    So white inside the artwork survives, which "make white transparent"
    would have hollowed out.
    """
    a = np.asarray(image).astype(np.int16)
    h, w = a.shape[:2]
    corners = np.array([a[0, 0, :3], a[0, w - 1, :3],
                        a[h - 1, 0, :3], a[h - 1, w - 1, :3]], dtype=np.int16)
    page = corners.mean(axis=0)
    like_page = (np.abs(a[..., :3] - page).max(axis=2) <= PAGE_TOLERANCE)

    seen = np.zeros((h, w), dtype=bool)
    queue: deque = deque()
    for x in range(w):
        for y in (0, h - 1):
            if like_page[y, x] and not seen[y, x]:
                seen[y, x] = True
                queue.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if like_page[y, x] and not seen[y, x]:
                seen[y, x] = True
                queue.append((y, x))
    while queue:
        y, x = queue.popleft()
        for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
            if 0 <= ny < h and 0 <= nx < w and like_page[ny, nx] and not seen[ny, nx]:
                seen[ny, nx] = True
                queue.append((ny, nx))

    out = np.asarray(image).copy()
    out[seen, 3] = 0
    return Image.fromarray(out, "RGBA")


def squared(image: Image.Image, keep_margins: bool) -> Image.Image:
    """Trim the empty margins, then centre what is left on a square."""
    if not keep_margins:
        box = image.getbbox()           # None when the image is all empty
        if box:
            image = image.crop(box)
    side = max(image.size)
    if image.size == (side, side):
        return image
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    return canvas


def scaled(icon: Image.Image, size: int) -> Image.Image:
    """One size of it, resized without letting the background back in."""
    a = np.asarray(icon).astype(np.float64)
    alpha = a[..., 3:4] / 255.0
    premultiplied = np.dstack([a[..., :3] * alpha, a[..., 3:4]]).astype(np.uint8)
    small = np.asarray(
        Image.fromarray(premultiplied, "RGBA").resize((size, size), Image.LANCZOS)
    ).astype(np.float64)
    out_alpha = small[..., 3:4]
    share = np.where(out_alpha > 0, out_alpha / 255.0, 1.0)
    out_rgb = np.clip(small[..., :3] / share, 0, 255)
    return Image.fromarray(np.dstack([out_rgb, out_alpha]).astype(np.uint8), "RGBA")


def main(argv: list[str]) -> int:
    args = [a for a in argv[1:] if not a.startswith("-")]
    flags = {a for a in argv[1:] if a.startswith("-")}
    unknown = flags - {"--cut", "--keep-margins", "-h", "--help"}
    if unknown or "-h" in flags or "--help" in flags or len(args) != 1:
        if unknown:
            print(f"Unknown option: {', '.join(sorted(unknown))}\n", file=sys.stderr)
        print(__doc__)
        return 0 if not unknown and args else 2

    source = Path(args[0]).expanduser()
    if not source.is_file():
        print(f"No artwork at {source}", file=sys.stderr)
        return 2

    icon = Image.open(source).convert("RGBA")
    opaque = np.asarray(icon)[..., 3].min() == 255
    if "--cut" in flags:
        icon = cut_page(icon)
    elif opaque:
        print("Note: every pixel is opaque, so the icon will be a square "
              "block of artwork.\n      If it is a drawing on a plain "
              "background, run again with --cut.")
    icon = squared(icon, "--keep-margins" in flags)

    if min(icon.size) < 256:
        print(f"Note: the artwork is only {icon.width}px across after "
              f"trimming, so the big\n      sizes are enlarged from it. "
              f"1024px square makes the sharpest icon.")

    at = {}

    def sized(n: int) -> Image.Image:
        if n not in at:
            at[n] = scaled(icon, n)
        return at[n]

    png = ROOT / "dlc_labeler" / "static" / "icon.png"
    sized(512).save(png)

    # One image per size rather than one image and a list of sizes:
    # Pillow's own downscale inside save() is the naive one this file
    # exists to avoid.
    ico = ROOT / "icon.ico"
    biggest = max(ICO_SIZES)
    sized(biggest).save(
        ico,
        sizes=[(s, s) for s in ICO_SIZES],
        append_images=[sized(s) for s in ICO_SIZES if s != biggest],
    )

    # macOS reads one square and makes its own sizes from it, and wants
    # the largest the Dock and Finder will ever ask for.
    bundle = ROOT / "DLC Labeler.app"
    icns = bundle / "Contents" / "Resources" / "icon.icns"
    icns.parent.mkdir(parents=True, exist_ok=True)
    sized(1024).save(icns)
    # Finder caches a bundle's icon by its modification time, so a rebuilt
    # icon in an unchanged bundle often shows the old picture.
    bundle.touch(exist_ok=True)

    print(f"{png.relative_to(ROOT)} (512)")
    print(f"{ico.relative_to(ROOT)} ({', '.join(str(s) for s in ICO_SIZES)})")
    print(f"{icns.relative_to(ROOT)} (1024)")
    print()
    print("On Windows, run make_shortcut.bat so the shortcut picks it up.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
