"""The local page: a real server on this computer, with fake map and address answers."""
import http.client
import io
import json
import os
import threading
import zipfile

import pytest
from PIL import Image

import app
import geotag
from test_geotag import photo, server  # noqa: F401  (server is a fixture)


class Page:
    def __init__(self, port):
        self.port = port

    def __call__(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        sent = {"X-Photo-Stamp": "1", **{k.replace("_", "-"): v for k, v in headers.items()}}
        c.request(method, path, body, sent)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def add(self, path, name="a.jpg"):
        with open(path, "rb") as f:
            r, data = self("POST", f"/photos?name={name}", f.read())
        assert r.status == 201
        return json.loads(data)


@pytest.fixture
def page(server):  # noqa: F811
    s = app.serve()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield Page(s.server_address[1])
    s.shutdown()
    s.server_close()
    s.store.close()
    assert not os.path.exists(s.store.folder)


def test_page_and_example_load(page):
    for path in app.PAGES:
        assert page("GET", path)[0].status == 200
    r, data = page("POST", "/example", "")
    assert r.status == 201 and json.loads(data)["coords"]


def test_download_matches_the_command_line(page, tmp_path):
    src = photo(tmp_path / "a.jpg")
    info = page.add(src)
    r, data = page("GET", f"/photos/{info['id']}/download?time=0")
    assert "a-labelled.jpg" in r.headers["Content-Disposition"]
    buf = io.BytesIO()
    geotag.stamp(Image.open(src), show_time=False).save(buf, "JPEG", quality=92)
    assert data == buf.getvalue()
    assert not Image.open(io.BytesIO(data)).getexif()


def test_each_photo_keeps_its_own_settings_in_the_zip(page, tmp_path):
    src = photo(tmp_path / "a.jpg")
    items = [{"id": page.add(src)["id"], "map": 0}, {"id": page.add(src)["id"]}]
    r, data = page("POST", "/zip", json.dumps(items))
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.namelist() == ["a-labelled.jpg", "a-labelled-2.jpg"]
    assert z.read("a-labelled.jpg") != z.read("a-labelled-2.jpg")


def test_photo_without_location(page, tmp_path):
    info = page.add(photo(tmp_path / "a.jpg", gps=False))
    assert info["coords"] == ""
    assert page("GET", f"/photos/{info['id']}/original")[0].status == 200
    assert page("GET", f"/photos/{info['id']}/preview")[0].status == 422


def test_offline_preview_is_marked_and_tried_again(page, tmp_path, server):  # noqa: F811
    pid = page.add(photo(tmp_path / "a.jpg"))["id"]
    server.down = True
    assert page("GET", f"/photos/{pid}/preview")[0].headers["X-Incomplete"]
    server.down = False
    assert not page("GET", f"/photos/{pid}/preview")[0].headers["X-Incomplete"]


def test_bad_input_is_refused(page, tmp_path):
    assert page("POST", "/photos?name=a.jpg", b"not a photo")[0].status == 415
    Image.new("RGB", (9, 9)).save(tmp_path / "a.png")
    assert page("POST", "/photos", (tmp_path / "a.png").read_bytes())[0].status == 415
    pid = page.add(photo(tmp_path / "a.jpg"))["id"]
    assert page("GET", f"/photos/{pid}/preview?zoom=99")[0].status == 400
    assert page("GET", "/../geotag.py")[0].status == 404
    assert page("DELETE", f"/photos/{pid}")[0].status == 200
    assert page("GET", f"/photos/{pid}/thumb")[0].status == 404


def test_other_web_pages_cannot_use_it(page):
    assert page("GET", "/", Host="evil.example")[0].status == 403
    assert page("POST", "/example", "", Origin="http://evil.example")[0].status == 403
    assert page("POST", "/example", "", X_Photo_Stamp="0")[0].status == 403
