#!/usr/bin/env python3
"""Get photos uploaded to images/gallery/ ready for the website.

For every photo in images/gallery/ that isn't a processed .webp listed in
_data/gallery.yml (so: anything someone just uploaded), this script
  * finds the date it was taken (from the photo's own EXIF data; if it has none, the
    date it was first committed to the repo; if that's unknown too, today),
  * turns it upright, shrinks it to at most 1600 px on the long side and saves it as
    WebP, which also drops all of its metadata, including any GPS location,
  * renames it YYYY-MM-DD-original-name.webp and deletes the upload,
  * lists it in _data/gallery.yml with that date (or fixes the path, if someone had
    already listed the upload there with a caption),
  * records each listed photo's width and height, for the page's row layout.

    python scripts/process_gallery.py            # run by the "Update and deploy site" workflow
    python scripts/process_gallery.py --root DIR # run on another copy of the site (testing)

Needs Pillow; iPhone HEIC photos also need pillow-heif (scripts/requirements.txt).
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

import yaml
from PIL import Image, ImageOps

try:  # iPhone photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF = True
except ImportError:
    HEIF = False

PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff"}
MAX_SIDE = 1600
EXIF_IFD, DATETIME_ORIGINAL, DATETIME = 0x8769, 36867, 306


def taken_date(img: Image.Image) -> str | None:
    exif = img.getexif()
    for raw in (exif.get_ifd(EXIF_IFD).get(DATETIME_ORIGINAL), exif.get(DATETIME)):
        if raw:
            m = re.match(r"(\d{4})[:\-](\d{2})[:\-](\d{2})", str(raw))
            if m and m.group(1) != "0000":
                return "-".join(m.groups())
    return None


def committed_date(root: Path, path: Path) -> str | None:
    try:
        out = subprocess.run(["git", "log", "--diff-filter=A", "--format=%as", "-1", "--", str(path)],
                             cwd=root, capture_output=True, text=True, timeout=30).stdout.strip()
        return out or None
    except Exception:  # noqa: BLE001 - not a git checkout, etc.
        return None


def slug(stem: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    s = re.sub(r"^(img|dsc|pxl|photo|image)-?", "", s) or "photo"
    return s[:40].strip("-") or "photo"


def add_sizes(root: Path, text: str) -> tuple[str, int]:
    """Add width:/height: to entries that lack them, so the page can lay out rows of
    photos at their natural shapes before the photos have loaded."""
    entries = yaml.safe_load(text) or []
    count = 0
    for e in entries:
        if not isinstance(e, dict) or not e.get("image") or e.get("width"):
            continue
        f = root / str(e["image"]).lstrip("/")
        if not f.exists():
            continue
        try:
            with Image.open(f) as im:
                w, h = ImageOps.exif_transpose(im).size
        except Exception:  # noqa: BLE001
            continue
        pat = rf"^- image: {re.escape(str(e['image']))}[ \t]*\n"
        new, n = re.subn(pat, lambda m: m.group(0) + f"  width: {w}\n  height: {h}\n", text, count=1, flags=re.M)
        if n:
            text, count = new, count + 1
    return text, count


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = ap.parse_args()
    root = args.root.resolve()
    gallery_dir = root / "images" / "gallery"
    data_file = root / "_data" / "gallery.yml"
    text = data_file.read_text(encoding="utf-8") if data_file.exists() else ""
    entries = yaml.safe_load(text) or []
    listed = {e.get("image"): e for e in entries if isinstance(e, dict)}

    todo = []
    for f in sorted(gallery_dir.iterdir()) if gallery_dir.exists() else []:
        if not f.is_file() or f.suffix.lower() not in PHOTO_EXT:
            continue
        web = f"/images/gallery/{f.name}"
        if f.suffix.lower() == ".webp" and web in listed:
            continue  # already processed
        todo.append(f)

    if not todo:
        text, sized = add_sizes(root, text)
        if sized:
            data_file.write_text(text, encoding="utf-8")
            print(f"Recorded the size of {sized} photo(s).")
        print("No new gallery photos.")
        return 0

    added = []
    for f in todo:
        if f.suffix.lower() in {".heic", ".heif"} and not HEIF:
            print(f"  skipped {f.name}: install pillow-heif to read HEIC photos", file=sys.stderr)
            continue
        try:
            img = Image.open(f)
            date = taken_date(img)
            source = "photo's own date"
            img = ImageOps.exif_transpose(img)
        except Exception as e:  # noqa: BLE001
            print(f"  skipped {f.name}: can't read it ({e})", file=sys.stderr)
            continue
        if not date:
            date, source = committed_date(root, f.relative_to(root)), "upload date"
        if not date:
            date, source = dt.date.today().isoformat(), "today"
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        base = f"{date}-{slug(f.stem)}"
        out = gallery_dir / f"{base}.webp"
        n = 2
        while out.exists() and out != f:
            out = gallery_dir / f"{base}-{n}.webp"
            n += 1
        img.save(out, "WEBP", quality=82, method=6)   # no exif= argument: metadata is dropped
        if out != f:
            f.unlink()

        old_web, new_web = f"/images/gallery/{f.name}", f"/images/gallery/{out.name}"
        if old_web in listed:
            # Someone already listed the upload (maybe with a caption): point it at the new file
            entry = listed[old_web]
            replacement = f"- image: {new_web}\n" + ("" if entry.get("date") else f"  date: {date}\n")
            text = re.sub(rf"^- image: {re.escape(old_web)}[ \t]*\n", lambda m: replacement, text, count=1, flags=re.M)
        else:
            text = text.rstrip("\n") + (
                f"\n\n- image: {new_web}\n  date: {date}\n"
                f"  # added automatically from {f.name} ({source}); add a caption: and album: if you like\n")
        added.append(f"{f.name} -> {out.name} ({source})")

    text, sized = add_sizes(root, text)
    data_file.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
    if sized:
        print(f"Recorded the size of {sized} photo(s).")
    print(f"Processed {len(added)} gallery photo(s):")
    for a in added:
        print("  " + a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
