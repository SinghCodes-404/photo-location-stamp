#!/usr/bin/env python3
"""The photo stamp as a page in your browser.

    python3 app.py

The page is served from this computer, to this computer only. Photos are kept
in a temporary folder that is deleted when the program stops.
"""
import argparse
import io
import json
import os
import re
import secrets
import shutil
import signal
import sys
import tempfile
import threading
import webbrowser
import zipfile
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlsplit

from PIL import Image, ImageOps

import geotag
import osm

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
EXAMPLE = os.path.join(HERE, "docs", "before.jpg")
MAX_BYTES = 100 * 1024 * 1024
PREVIEW, THUMB = 1800, 240
PAGES = {"/": ("index.html", "text/html; charset=utf-8"),
         "/style.css": ("style.css", "text/css; charset=utf-8"),
         "/app.js": ("app.js", "text/javascript; charset=utf-8")}
PARTS = ("map", "place", "address", "coords", "time")


class Problem(Exception):
    """Something to tell the person, with an HTTP status."""

    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


def _jpeg(img, quality=92):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def _settings(raw):
    """Turn the page's choices into arguments for geotag.stamp()."""
    try:
        zoom = int(raw.get("zoom", geotag.ZOOM))
    except (TypeError, ValueError):
        raise Problem(400, "That map size is not valid.")
    lang = str(raw.get("lang", "en"))
    if not 1 <= zoom <= 19 or not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z]{2,4})?", lang):
        raise Problem(400, "Those settings are not valid.")
    chosen = {f"show_{p}": str(raw.get(p, "1")) == "1" for p in PARTS}
    return {**chosen, "zoom": zoom, "lang": lang}


class Store:
    """The photos added since the program started."""

    def __init__(self):
        self.folder = tempfile.mkdtemp(prefix="photo-stamp-")
        self.photos = {}
        self.render_lock = threading.Lock()      # one large photo in memory at a time
        self.preview = lru_cache(maxsize=24)(self._preview)

    def close(self):
        shutil.rmtree(self.folder, ignore_errors=True)

    def path(self, pid):
        if pid not in self.photos:
            raise Problem(404, "That photo is no longer open. Add it again.")
        return os.path.join(self.folder, pid)

    def add(self, name, data, example=False):
        try:
            with Image.open(io.BytesIO(data)) as img:
                if img.format not in ("JPEG", "MPO"):
                    raise Problem(415, "Only JPEG photos work. Convert this one first.")
                gps, taken = geotag.read_gps(img), geotag.read_time(img)
                img.draft("RGB", (THUMB * 2, THUMB * 2))
                small = ImageOps.exif_transpose(img).convert("RGB")
        except Problem:
            raise
        except Exception:
            raise Problem(415, "This file could not be read as a photo.")
        small.thumbnail((THUMB, THUMB))
        small.info = {}
        pid = secrets.token_urlsafe(12)
        with open(os.path.join(self.folder, pid), "wb") as f:
            f.write(data)
        when = ""
        if taken:
            when = f"{taken[0]:%d/%m/%Y %I:%M %p}" + (f" GMT {taken[1]}" if taken[1] else "")
        info = {"id": pid, "name": os.path.basename(name.replace("\\", "/"))[:200] or "photo.jpg",
                "coords": f"{gps[0]:.6f}, {gps[1]:.6f}" if gps else "",
                "time": when, "example": example}
        self.photos[pid] = {"info": info, "gps": gps, "thumb": _jpeg(small, 82)}
        return info

    def remove(self, pid):
        path = self.path(pid)
        del self.photos[pid]
        os.remove(path)

    def place(self, pid, lang):
        self.path(pid)
        gps = self.photos[pid]["gps"]
        if not gps:
            return {"place": "", "address": ""}
        try:
            place, address = osm.reverse_geocode(*gps, lang)
        except (OSError, ValueError):
            raise Problem(502, "The address service did not answer.")
        return {"place": place, "address": address}

    def label(self, pid, settings):
        """(labelled image, notes) at full size."""
        notes = []
        with self.render_lock, Image.open(self.path(pid)) as img:
            try:
                return geotag.stamp(img, warn=notes.append, **settings), notes
            except geotag.NoLocation:
                raise Problem(422, "This photo has no location saved in it.")

    def _preview(self, pid, items):
        img, notes = self.label(pid, dict(items))
        img.thumbnail((PREVIEW, PREVIEW), Image.LANCZOS)
        if notes:
            raise Incomplete(_jpeg(img, 88), notes)      # shown, but not remembered
        return _jpeg(img, 88)

    def original(self, pid):
        with self.render_lock, Image.open(self.path(pid)) as img:
            img.draft("RGB", (PREVIEW, PREVIEW))
            out = ImageOps.exif_transpose(img).convert("RGB")
        out.thumbnail((PREVIEW, PREVIEW), Image.LANCZOS)
        out.info = {}
        return _jpeg(out, 88)

    def file_name(self, pid):
        self.path(pid)
        return os.path.splitext(self.photos[pid]["info"]["name"])[0] + "-labelled.jpg"

    def bundle(self, items):
        """A zip file (open, at the start) with every photo in `items`."""
        out, used = tempfile.TemporaryFile(dir=self.folder), set()
        try:
            with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
                for item in items:
                    img, _ = self.label(item["id"], _settings(item))
                    stem = name = self.file_name(item["id"])
                    n = 2
                    while name.lower() in used:
                        name = f"{stem[:-4]}-{n}.jpg"
                        n += 1
                    used.add(name.lower())
                    z.writestr(name, _jpeg(img))
        except BaseException:
            out.close()
            raise
        out.seek(0)
        return out


class Incomplete(Exception):
    """A preview made while the map or address was unavailable."""


class Handler(BaseHTTPRequestHandler):
    server_version = "PhotoStamp"
    sys_version = ""

    def log_message(self, *args):
        pass

    def _send(self, body, kind="application/json", status=200, **headers):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'")
        for key, value in headers.items():
            self.send_header(key.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value, status=200):
        self._send(json.dumps(value).encode(), status=status)

    def _body(self, limit):
        try:
            size = int(self.headers.get("Content-Length", ""))
        except ValueError:
            size = -1
        if not 0 <= size <= limit:
            self.close_connection = True
            raise Problem(413, "This file is too large.")
        return self.rfile.read(size)

    def _guard(self, changes=False):
        """Refuse requests that come from other web pages."""
        port = self.server.server_address[1]
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        if self.headers.get("Host") not in allowed:
            raise Problem(403, "Not allowed.")
        if origin and origin not in {f"http://{h}" for h in allowed}:
            raise Problem(403, "Not allowed.")
        if changes and self.headers.get("X-Photo-Stamp") != "1":
            raise Problem(403, "Not allowed.")

    def _run(self, work, changes=False):
        try:
            self._guard(changes)
            work()
        except Problem as e:
            self._json({"error": str(e)}, e.status)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            print(f"  error  {e!r}", file=sys.stderr)
            self._json({"error": "Something went wrong with this photo."}, 500)

    def do_GET(self):
        self._run(self._get)

    def do_POST(self):
        self._run(self._post, changes=True)

    def do_DELETE(self):
        self._run(self._delete, changes=True)

    def _get(self):
        url, store = urlsplit(self.path), self.server.store
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path in PAGES:
            name, kind = PAGES[url.path]
            with open(os.path.join(WEB, name), "rb") as f:
                return self._send(f.read(), kind)
        m = re.fullmatch(r"/photos/([\w-]+)/(thumb|original|preview|place|download)", url.path)
        if not m:
            raise Problem(404, "Not found.")
        pid, what = m.groups()
        if what == "thumb":
            store.path(pid)
            self._send(store.photos[pid]["thumb"], "image/jpeg")
        elif what == "original":
            self._send(store.original(pid), "image/jpeg")
        elif what == "place":
            self._json(store.place(pid, _settings(query)["lang"]))
        elif what == "preview":
            try:
                self._send(store.preview(pid, tuple(_settings(query).items())), "image/jpeg")
            except Incomplete as e:
                self._send(e.args[0], "image/jpeg", X_Incomplete="1")
        else:
            img, _ = store.label(pid, _settings(query))
            name = quote(store.file_name(pid))
            self._send(_jpeg(img), "image/jpeg",
                       Content_Disposition=f"attachment; filename*=UTF-8''{name}")

    def _post(self):
        url, store = urlsplit(self.path), self.server.store
        if url.path == "/photos":
            name = parse_qs(url.query).get("name", ["photo.jpg"])[0]
            self._json(store.add(name, self._body(MAX_BYTES)), 201)
        elif url.path == "/example":
            self._body(1024)
            with open(EXAMPLE, "rb") as f:
                self._json(store.add("summer-palace.jpg", f.read(), example=True), 201)
        elif url.path == "/zip":
            try:
                items = json.loads(self._body(1024 * 1024))
                items = [dict(i, id=str(i["id"])) for i in items]
            except (ValueError, TypeError, KeyError):
                raise Problem(400, "That request was not understood.")
            with store.bundle(items) as f:
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
                self.end_headers()
                shutil.copyfileobj(f, self.wfile)
        else:
            raise Problem(404, "Not found.")

    def _delete(self):
        m = re.fullmatch(r"/photos/([\w-]+)", self.path)
        if not m:
            raise Problem(404, "Not found.")
        self.server.store.remove(m.group(1))
        self._json({})


def serve(port=0):
    """A ready server on this computer only. The caller runs and closes it."""
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.store = Store()
    return server


def main(argv=None):
    ap = argparse.ArgumentParser(description="Label photos in your browser.")
    ap.add_argument("--port", type=int, default=8765, help="default: 8765")
    ap.add_argument("--no-browser", action="store_true", help="do not open the page")
    args = ap.parse_args(argv)
    try:
        server = serve(args.port)
    except OSError:
        server = serve()                 # that port is taken, use any free one
    address = f"http://127.0.0.1:{server.server_address[1]}"
    print(f"Photo stamp is open at {address}\nPress Ctrl+C here to stop it.", flush=True)

    def stop(*_):
        raise KeyboardInterrupt

    for name in ("SIGINT", "SIGTERM", "SIGHUP"):     # also when the terminal is closed
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), stop)
    try:
        if not args.no_browser:
            webbrowser.open(address)
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
        server.store.close()


if __name__ == "__main__":
    main()
