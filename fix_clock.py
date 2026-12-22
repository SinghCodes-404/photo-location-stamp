#!/usr/bin/env python3
"""Correct photo times when the phone or camera clock was wrong.

Find one photo where you know the real time. Give the time the camera saved and
the real time. Every photo is moved by that same difference, so the order and
the gaps between photos stay exactly as they were recorded.

    python3 fix_clock.py Holiday --camera "2026-06-24 09:12" --real "2026-06-24 10:40"

Corrected copies go to ./clock-fixed/. The originals are never changed, and the
picture itself is not re-compressed.
"""
import argparse
import os
import re
import shutil
import sys
from datetime import datetime

import piexif

from geotag import collect

OUT_DIR = "clock-fixed"
EXIF_FORMAT = "%Y:%m:%d %H:%M:%S"
FIELDS = [("Exif", piexif.ExifIFD.DateTimeOriginal),
          ("Exif", piexif.ExifIFD.DateTimeDigitized),
          ("0th", piexif.ImageIFD.DateTime)]
# The GPS time is left alone: it comes from the satellites, not the phone clock.


def shift_times(exif, shift):
    """Move every saved camera time in `exif`. Returns (old, new) of the first."""
    first = None
    for group, tag in FIELDS:
        raw = exif.get(group, {}).get(tag)
        try:
            old = datetime.strptime((raw or b"").decode("ascii").strip("\0 "), EXIF_FORMAT)
        except ValueError:
            continue
        new = old + shift
        exif[group][tag] = new.strftime(EXIF_FORMAT).encode()
        first = first or (old, new)
    return first


def dump(exif):
    """piexif.dump, leaving out the odd tags some phones write that it rejects."""
    while True:
        try:
            return piexif.dump(exif)
        except ValueError as e:
            m = re.search(r"(\d+) in (\w+) IFD", str(e))
            if not m or int(m.group(1)) not in exif.get(m.group(2), {}):
                raise
            del exif[m.group(2)][int(m.group(1))]


def _when(value):
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError('write it like "2026-06-24 09:12"')


def main(argv=None):
    ap = argparse.ArgumentParser(description="Correct photo times when the clock was wrong.")
    ap.add_argument("paths", nargs="+", metavar="PHOTO_OR_FOLDER")
    ap.add_argument("--camera", type=_when, required=True, help="time the camera saved")
    ap.add_argument("--real", type=_when, required=True, help="real time of that same photo")
    ap.add_argument("-o", "--out", default=OUT_DIR, help=f"output folder (default: {OUT_DIR})")
    ap.add_argument("--dry-run", action="store_true", help="show the new times, save nothing")
    args = ap.parse_args(argv)
    shift = args.real - args.camera

    done = total = 0
    for src, dst in collect(args.paths, args.out):
        total += 1
        try:
            if os.path.abspath(src) == os.path.abspath(dst):
                raise ValueError("the output folder is the photo's own folder")
            exif = piexif.load(src)
            times = shift_times(exif, shift)
            if not times:
                print(f"  skip  {src}: no time saved in this photo")
                continue
            if not args.dry_run:
                data = dump(exif)
                os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
                shutil.copyfile(src, dst)
                piexif.insert(data, dst)
        except Exception as e:
            print(f"  fail  {src}: {e}")
        else:
            done += 1
            print(f"  ok    {src}: {times[0]} -> {times[1]}")
    print(f"\n{done} of {total} photos " + ("would be corrected" if args.dry_run
          else f"corrected, saved in {args.out}/"))
    return 0 if done == total else 1


if __name__ == "__main__":
    sys.exit(main())
