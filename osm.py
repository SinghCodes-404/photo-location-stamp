"""Address lookup and map pictures from OpenStreetMap.

Written to follow the usage policies of the public servers:
  https://operations.osmfoundation.org/policies/nominatim/
  https://operations.osmfoundation.org/policies/tiles/

That means: at most one address lookup per second, every answer kept on disk,
map tiles reused until the server says they are out of date, only the tiles
that are drawn are requested, and requests name this app. Both servers can be
swapped with environment variables, without editing the code.
"""
import hashlib
import io
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

VERSION = "2.0"
USER_AGENT = os.environ.get("PHOTO_STAMP_USER_AGENT", f"photo-location-stamp/{VERSION}")
TILE_URL = os.environ.get(
    "PHOTO_STAMP_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png")
GEOCODER_URL = os.environ.get(
    "PHOTO_STAMP_GEOCODER_URL", "https://nominatim.openstreetmap.org/reverse")
ATTRIBUTION = os.environ.get(
    "PHOTO_STAMP_ATTRIBUTION", "© OpenStreetMap contributors")

TILE = 256
WEEK = 7 * 24 * 3600
LOOKUP_GAP = 1.1        # seconds between address lookups
_lock = threading.Lock()
_last_lookup = float("-inf")


def cache_dir():
    if os.environ.get("PHOTO_STAMP_CACHE"):
        return os.environ["PHOTO_STAMP_CACHE"]
    home = os.path.expanduser("~")
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA", home)
    elif sys.platform == "darwin":
        base = os.path.join(home, "Library", "Caches")
    else:
        base = os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache")
    return os.path.join(base, "photo-location-stamp")


def _get(url, headers=None):
    """GET `url`. Returns (body, response headers)."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read(), r.headers


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# -- address ---------------------------------------------------------------

def _title(addr, full):
    """Short heading: place, state, country."""
    place = next((addr[k] for k in ("village", "town", "city", "suburb", "hamlet",
                                    "county", "municipality") if addr.get(k)), "")
    parts = []
    for p in (place, addr.get("state"), addr.get("country")):
        if p and p not in parts:
            parts.append(p)
    return ", ".join(parts) or full.split(",")[0]


def reverse_geocode(lat, lon, lang="en"):
    """Return (short title, full address).

    Answers are shared between points about 10 m apart, so a burst of photos
    from one spot needs a single lookup.
    """
    global _last_lookup
    query = {"format": "jsonv2", "lat": f"{lat:.4f}", "lon": f"{lon:.4f}",
             "zoom": 18, "addressdetails": 1}
    url = GEOCODER_URL + "?" + urllib.parse.urlencode(query)
    name = hashlib.sha256(f"{url}|{lang}".encode()).hexdigest()[:32]
    path = os.path.join(cache_dir(), "address", name + ".json")

    with _lock:
        data = _read_json(path)
        if data is None:
            time.sleep(max(0.0, _last_lookup + LOOKUP_GAP - time.monotonic()))
            try:
                body, _ = _get(url, {"Accept-Language": lang})
            finally:
                _last_lookup = time.monotonic()
            data = json.loads(body)
            _write(path, json.dumps(data).encode())

    full = data.get("display_name")
    if not full:                       # open sea and similar
        return f"{lat:.4f}, {lon:.4f}", ""
    return _title(data.get("address", {}), full), full


# -- map -------------------------------------------------------------------

def _lifetime(headers):
    m = re.search(r"max-age=(\d+)", headers.get("Cache-Control") or "")
    return int(m.group(1)) if m else WEEK


def fetch_tile(z, x, y):
    """One map tile as an RGB image, from disk while it is still fresh."""
    url = TILE_URL.format(z=z, x=x, y=y)
    source = hashlib.sha256(TILE_URL.encode()).hexdigest()[:8]
    base = os.path.join(cache_dir(), "tiles", source, str(z), str(x), str(y))
    meta = _read_json(base + ".json")
    if meta and not os.path.exists(base + ".png"):
        meta = None

    if not meta or meta["expires"] < time.time():
        ask = {}
        if meta and meta.get("etag"):
            ask["If-None-Match"] = meta["etag"]
        if meta and meta.get("modified"):
            ask["If-Modified-Since"] = meta["modified"]
        try:
            body, headers = _get(url, ask)
            _write(base + ".png", body)
            new = {"etag": headers.get("ETag"), "modified": headers.get("Last-Modified")}
        except urllib.error.HTTPError as e:
            if e.code != 304:
                raise
            headers, new = e.headers, dict(meta)
        new["expires"] = time.time() + _lifetime(headers)
        _write(base + ".json", json.dumps(new).encode())

    with open(base + ".png", "rb") as f:
        return Image.open(io.BytesIO(f.read())).convert("RGB")


def map_image(lat, lon, view, zoom=17):
    """A `view` x `view` pixel map centred on the point.

    Raises OSError if any tile is unavailable, so a photo never silently gets
    a blank map.
    """
    lat = max(-85.05, min(85.05, lat))
    n = 2 ** zoom
    px = (lon + 180.0) / 360.0 * n * TILE
    py = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n * TILE
    left, top = round(px - view / 2), round(py - view / 2)

    out = Image.new("RGB", (view, view), (230, 230, 230))
    for tx in range(left // TILE, (left + view - 1) // TILE + 1):
        for ty in range(top // TILE, (top + view - 1) // TILE + 1):
            if 0 <= ty < n:
                out.paste(fetch_tile(zoom, tx % n, ty), (tx * TILE - left, ty * TILE - top))
    return out
