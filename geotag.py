#!/usr/bin/env python3
"""Label photos with where they were taken.

Reads the GPS position a phone saves inside each photo and adds a banner with a
small map, the place name, the address, the coordinates, and the capture time.

    python3 geotag.py photo.jpg          one or more photos
    python3 geotag.py Holiday            a folder and everything inside it
    python3 geotag.py                    every photo in the current folder

Labelled copies go to ./geotagged/. The originals are never changed.
"""
import argparse
import math
import os
import re
import sys
from datetime import datetime

from PIL import Image, ImageDraw, ImageOps

import fonts
import osm

OUT_DIR = "geotagged"
ZOOM = 17

# Banner layout, as fractions of the photo's longer side.
MAP_F = 0.150
TITLE_F = 0.0200
BODY_F = 0.0145
GAP_F = 0.0070
MARGIN_F = 0.015

GPS_IFD, EXIF_IFD = 0x8825, 0x8769


class NoLocation(Exception):
    """The photo has no usable GPS position."""


# -- reading the photo -----------------------------------------------------

def _degrees(values):
    """(degrees, minutes, seconds) -> float, or None if any part is invalid.
    Some phones write 0/0 when they had no GPS fix."""
    try:
        d, m, s = (float(v) for v in values)
    except (ZeroDivisionError, ValueError, TypeError):
        return None
    total = d + m / 60 + s / 3600
    return total if math.isfinite(total) else None


def read_gps(img):
    """(lat, lon) in decimal degrees, or None."""
    gps = img.getexif().get_ifd(GPS_IFD)
    lat, lon = _degrees(gps.get(2)), _degrees(gps.get(4))
    if lat is None or lon is None:
        return None
    if str(gps.get(1, "")).upper().startswith("S"):
        lat = -lat
    if str(gps.get(3, "")).upper().startswith("W"):
        lon = -lon
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    if abs(lat) < 1e-6 and abs(lon) < 1e-6:      # placeholder, not a real place
        return None
    return lat, lon


def read_time(img):
    """(datetime, "+05:30" or None) from the photo, or None."""
    exif = img.getexif()
    detail = exif.get_ifd(EXIF_IFD)
    if detail.get(0x9003):
        raw, offset = detail[0x9003], detail.get(0x9011)
    else:
        raw, offset = exif.get(0x0132), detail.get(0x9010)
    try:
        when = datetime.strptime(str(raw).strip("\0 "), "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    offset = str(offset or "").strip("\0 ")
    return when, offset if re.fullmatch(r"[+-]\d\d:\d\d", offset) else None


# -- drawing ---------------------------------------------------------------

def _wrap(text, font, width):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if not cur or fonts.width(trial, font) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    return lines + [cur] if cur else lines


def _line_height(font):
    top, bottom = font.getbbox("Ag")[1::2]
    return bottom - top


def _ascent(font):
    """Height of a capital letter above the baseline."""
    return -font.getbbox("A", anchor="ls")[1]


def draw_map(lat, lon, size, zoom=ZOOM):
    """Square map with a pin on the exact spot and the map credit."""
    view = max(160, min(320, size))
    mp = osm.map_image(lat, lon, view, zoom).resize((size, size), Image.LANCZOS)

    # The pin is drawn 4x larger and scaled down, for smooth edges.
    r = max(7.0, size * 0.055)
    k, box = 4, int(r * 3) + 2
    pin = Image.new("RGBA", (box * k, box * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(pin)
    cx, tip = box * k / 2, box * k - k
    big = r * k
    cy = tip - 1.75 * big
    blue, white = (37, 116, 232, 255), (255, 255, 255, 255)
    d.polygon([(cx - big * 0.82, cy + big * 0.55), (cx + big * 0.82, cy + big * 0.55),
               (cx, tip)], fill=blue)
    d.ellipse([cx - big, cy - big, cx + big, cy + big], fill=blue)
    d.ellipse([cx - big * 0.38, cy - big * 0.38, cx + big * 0.38, cy + big * 0.38], fill=white)
    pin = pin.resize((box, box), Image.LANCZOS)
    mp.paste(pin, (round(size / 2 - box / 2), round(size / 2 - box + 1)), pin)

    d = ImageDraw.Draw(mp)
    credit = osm.ATTRIBUTION
    px = max(9, int(size * 0.052))
    font = fonts.load(px)
    while font.getlength(credit) > size - 8 and px > 7:
        px -= 1
        font = fonts.load(px)
    pad = max(2, px // 4)
    w, h = font.getlength(credit), px + 2 * pad
    d.rectangle([size - w - 2 * pad, size - h, size, size], fill=(255, 255, 255))
    d.text((size - pad, size - h / 2), credit, fill=(60, 60, 60), font=font, anchor="rm")
    return mp


def stamp(img, *, show_map=True, show_place=True, show_address=True, show_coords=True,
          show_time=True, tz=None, lang="en", zoom=ZOOM, warn=print):
    """Return a labelled copy of a Pillow image.

    Raises NoLocation if the photo has no GPS position. If the address or map
    cannot be fetched the photo is still labelled with what is known, and
    `warn` is called with a message. The coordinates are sent to the map or
    address server only when that part of the label is switched on.
    """
    gps = read_gps(img)
    if not gps:
        raise NoLocation("no GPS position in this photo")
    lat, lon = gps
    taken = read_time(img) if show_time else None

    out = ImageOps.exif_transpose(img).convert("RGB")
    out.info = {}                       # do not carry GPS or other metadata over
    W, H = out.size
    unit = max(W, H)
    margin = max(6, int(unit * MARGIN_F))
    side = max(96, int(unit * MAP_F))

    title = address = ""
    if show_place or show_address:
        try:
            title, address = osm.reverse_geocode(lat, lon, lang)
        except (OSError, ValueError) as e:
            warn(f"address lookup failed ({e}), leaving it out")
    mp = None
    if show_map:
        try:
            mp = draw_map(lat, lon, side, zoom)
        except (OSError, ValueError) as e:
            warn(f"map unavailable ({e}), leaving it out")

    text_x = margin + (side + margin if mp else 0)
    width = W - text_x - margin
    title_px, body_px = max(14, int(unit * TITLE_F)), max(11, int(unit * BODY_F))
    gap = max(3, int(unit * GAP_F))

    texts = []
    if show_place and title:
        texts.append(title)
    if show_address and address:
        texts.append(address)
    if show_coords:
        texts.append(f"Lat: {lat:.6f}°  Long: {lon:.6f}°")
    if taken:
        when, offset = taken
        offset = offset or tz
        texts.append(f"{when:%A, %d/%m/%Y %I:%M %p}" + (f" GMT {offset}" if offset else ""))
    if not texts and not mp:
        return out

    lines = []
    for i, text in enumerate(texts):        # the first line is the heading
        font = fonts.load(body_px if i else title_px, bold=not i)
        lines += [(line, font) for line in _wrap(text, font, width)]

    text_h = max(0, sum(_line_height(f) + gap for _, f in lines) - gap)
    banner = min(H, max(side if mp else 0, text_h) + 2 * margin)
    top = H - banner

    shade = Image.new("L", (1, banner))
    for y in range(banner):
        shade.putpixel((0, y), int(215 * (y / banner) ** 0.55))
    out.paste((0, 0, 0), (0, top, W, H), shade.resize((W, banner)))
    if mp:
        out.paste(mp, (margin, H - margin - side))

    draw = ImageDraw.Draw(out)
    y = top + (banner - text_h) // 2
    for text, font in lines:
        fonts.draw(draw, text_x, y + _ascent(font), text, font, (255, 255, 255))
        y += _line_height(font) + gap
    return out


# -- command line ----------------------------------------------------------

def _is_photo(name):
    return name.lower().endswith((".jpg", ".jpeg"))


def collect(paths, out_dir=OUT_DIR):
    """Yield (input, output) paths. Folders keep their structure in `out_dir`."""
    out_abs = os.path.abspath(out_dir)
    if not paths:
        for name in sorted(os.listdir(".")):
            if _is_photo(name):
                yield name, os.path.join(out_dir, name)
    for path in paths:
        if os.path.isdir(path):
            parent = os.path.dirname(os.path.abspath(path))
            if os.path.abspath(path) == os.getcwd():
                parent = os.getcwd()
            for folder, subs, files in os.walk(path):
                subs[:] = sorted(s for s in subs
                                 if os.path.abspath(os.path.join(folder, s)) != out_abs)
                for name in sorted(files):
                    if _is_photo(name):
                        src = os.path.join(folder, name)
                        rel = os.path.relpath(os.path.abspath(src), parent)
                        yield src, os.path.join(out_dir, rel)
        else:
            yield path, os.path.join(out_dir, os.path.basename(path))


def _offset(value):
    if not re.fullmatch(r"[+-]\d\d:\d\d", value):
        raise argparse.ArgumentTypeError("write it like +05:30 or -05:00")
    return value


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Label photos with where they were taken.",
        epilog="Labelled copies go to a new folder. Originals are never changed.")
    ap.add_argument("paths", nargs="*", metavar="PHOTO_OR_FOLDER",
                    help="photos or folders (default: photos in this folder)")
    ap.add_argument("-o", "--out", default=OUT_DIR, help=f"output folder (default: {OUT_DIR})")
    ap.add_argument("--no-map", action="store_true", help="leave out the map")
    ap.add_argument("--no-place", action="store_true", help="leave out the place name")
    ap.add_argument("--no-address", action="store_true", help="leave out the full address")
    ap.add_argument("--no-coords", action="store_true", help="leave out the coordinates")
    ap.add_argument("--no-time", action="store_true", help="leave out the date and time")
    ap.add_argument("--tz", type=_offset, metavar="OFFSET",
                    help="time zone to show when the photo does not store one, "
                         "for example --tz=+05:30")
    ap.add_argument("--lang", default="en", help="language for place names (default: en)")
    ap.add_argument("--zoom", type=int, default=ZOOM, choices=range(1, 20), metavar="1-19",
                    help=f"map zoom, lower shows more area (default: {ZOOM})")
    args = ap.parse_args(argv)

    done = total = 0
    for src, dst in collect(args.paths, args.out):
        total += 1
        try:
            if os.path.abspath(src) == os.path.abspath(dst):
                raise ValueError("the output folder is the photo's own folder")
            with Image.open(src) as img:
                result = stamp(img, show_map=not args.no_map, show_place=not args.no_place,
                               show_address=not args.no_address,
                               show_coords=not args.no_coords, show_time=not args.no_time,
                               tz=args.tz, lang=args.lang, zoom=args.zoom, warn=lambda m: print(f"  note  {src}: {m}"))
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            result.save(dst, quality=92)
        except NoLocation:
            print(f"  skip  {src}: no GPS position saved in this photo")
        except Exception as e:
            print(f"  fail  {src}: {e}")
        else:
            done += 1
            print(f"  ok    {src} -> {dst}")
    print(f"\n{done} of {total} photos labelled, saved in {args.out}/")
    return 0 if done == total else 1


if __name__ == "__main__":
    sys.exit(main())
