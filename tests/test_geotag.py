"""Offline tests: map tiles and address answers are faked, nothing is sent."""
import io
import json
import os
import sys
import time

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fix_clock
import fonts
import geotag
import osm

ANSWER = {"display_name": "Tower Bridge, London, England, United Kingdom",
          "address": {"city": "London", "state": "England", "country": "United Kingdom"}}


class Server:
    """Stands in for both services and records what was asked."""

    def __init__(self):
        self.calls, self.down = [], False

    def __call__(self, url, headers=None):
        self.calls.append((url, headers or {}))
        if self.down:
            raise OSError("offline")
        if "reverse" in url:
            return json.dumps(ANSWER).encode(), {}
        buf = io.BytesIO()
        Image.new("RGB", (256, 256), (200, 220, 200)).save(buf, "PNG")
        return buf.getvalue(), {"Cache-Control": "max-age=1000", "ETag": '"a"'}


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTO_STAMP_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(osm, "LOOKUP_GAP", 0)
    s = Server()
    monkeypatch.setattr(osm, "_get", s)
    return s


def photo(path, lat=(51, 30, 20), ns="N", lon=(0, 4, 31), ew="W", size=(800, 600),
          orientation=None, taken="2024:08:15 15:47:00", offset=None, gps=True):
    exif = Image.Exif()
    if gps:
        exif.get_ifd(0x8825).update({1: ns, 2: lat, 3: ew, 4: lon})
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken
    if offset:
        exif.get_ifd(0x8769)[0x9011] = offset
    if orientation:
        exif[0x0112] = orientation
    Image.new("RGB", size, (90, 140, 200)).save(path, exif=exif)
    return str(path)


def test_reads_position_and_hemisphere(tmp_path):
    lat, lon = geotag.read_gps(Image.open(photo(tmp_path / "a.jpg", ns="S")))
    assert lat == pytest.approx(-51.505556, abs=1e-5)
    assert lon == pytest.approx(-0.075278, abs=1e-5)


@pytest.mark.parametrize("bad", [dict(gps=False), dict(lat=(0, 0, 0), lon=(0, 0, 0)),
                                 dict(lat=(95, 0, 0))])
def test_unusable_position_is_refused(tmp_path, server, bad):
    with pytest.raises(geotag.NoLocation):
        geotag.stamp(Image.open(photo(tmp_path / "a.jpg", **bad)))
    assert not server.calls


def test_time_zone_comes_from_the_photo(tmp_path):
    with_zone = photo(tmp_path / "a.jpg", offset="-05:00")
    without = photo(tmp_path / "b.jpg")
    assert geotag.read_time(Image.open(with_zone))[1] == "-05:00"
    assert geotag.read_time(Image.open(without))[1] is None


def test_stamp_draws_banner_and_drops_metadata(tmp_path, server):
    img = Image.open(photo(tmp_path / "a.jpg"))
    out = geotag.stamp(img)
    assert out.size == img.size
    assert out.getpixel((5, 5)) == img.convert("RGB").getpixel((5, 5))
    assert out.getpixel((795, 597)) != img.convert("RGB").getpixel((795, 597))
    out.save(tmp_path / "out.jpg")
    assert not dict(Image.open(tmp_path / "out.jpg").getexif())


def test_sideways_phone_photo_is_turned_upright(tmp_path, server):
    out = geotag.stamp(Image.open(photo(tmp_path / "a.jpg", orientation=6)))
    assert out.size == (600, 800)


def test_still_labels_when_offline(tmp_path, server):
    server.down = True
    notes = []
    geotag.stamp(Image.open(photo(tmp_path / "a.jpg")), warn=notes.append)
    assert len(notes) == 2


def test_lookups_and_tiles_are_reused(server):
    osm.reverse_geocode(51.50556, -0.07528)
    osm.reverse_geocode(51.50557, -0.07529)      # about a metre away
    osm.map_image(51.50556, -0.07528, 160)
    first = len(server.calls)
    osm.map_image(51.50556, -0.07528, 160)
    assert len([c for c in server.calls if "reverse" in c[0]]) == 1
    assert len(server.calls) == first


def test_expired_tile_is_checked_not_blindly_downloaded(server, monkeypatch):
    osm.fetch_tile(17, 1, 1)
    now = time.time()
    monkeypatch.setattr(osm.time, "time", lambda: now + 5000)
    osm.fetch_tile(17, 1, 1)
    assert server.calls[-1][1] == {"If-None-Match": '"a"'}


def test_lookups_are_spaced_out(server, monkeypatch):
    monkeypatch.setattr(osm, "LOOKUP_GAP", 0.2)
    osm.reverse_geocode(10, 10)
    start = time.monotonic()
    osm.reverse_geocode(20, 20)
    assert time.monotonic() - start >= 0.19


def test_works_without_any_system_font(monkeypatch, tmp_path, server):
    monkeypatch.setattr(fonts, "_index", dict)
    fonts.find.cache_clear()
    try:
        assert fonts.find() is None
        geotag.stamp(Image.open(photo(tmp_path / "a.jpg")))
    finally:
        fonts.find.cache_clear()


def test_command_line_folder(tmp_path, server, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Trip" / "Day1").mkdir(parents=True)
    src = photo(tmp_path / "Trip" / "Day1" / "a.jpg")
    photo(tmp_path / "Trip" / "b.jpg", gps=False)
    before = open(src, "rb").read()
    assert geotag.main(["Trip"]) == 1                # one photo had no position
    assert (tmp_path / "geotagged" / "Trip" / "Day1" / "a.jpg").exists()
    assert open(src, "rb").read() == before
    assert "1 of 2 photos labelled" in capsys.readouterr().out


def test_command_line_current_folder(tmp_path, server, monkeypatch):
    monkeypatch.chdir(tmp_path)
    photo(tmp_path / "a.jpg")
    assert geotag.main([]) == 0
    assert geotag.main(["."]) == 0                   # must not pick up its own output
    assert [p.name for p in (tmp_path / "geotagged").rglob("*.jpg")] == ["a.jpg"]


def test_mixed_scripts_keep_the_main_font_where_possible():
    main = fonts.load(20)
    pieces = fonts.runs("\u9752\u9f99 Road, Beijing", main)
    assert "".join(t for t, _ in pieces) == "\u9752\u9f99 Road, Beijing"
    assert pieces[-1] == ("Road, Beijing", main)


def test_vowel_signs_are_not_split_from_their_letters():
    name = "\u092e\u093e\u0932\u0947"                # Hindi, every second mark is a vowel sign
    assert [t for t, _ in fonts.runs(name + ", 20159", fonts.load(20))][0].startswith(name)


def test_clock_fix_moves_every_photo_by_the_same_amount(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Trip").mkdir()
    a = photo(tmp_path / "Trip" / "a.jpg", taken="2026:06:24 09:12:00")
    photo(tmp_path / "Trip" / "b.jpg", taken="2026:06:24 23:50:07")
    before = open(a, "rb").read()
    args = ["Trip", "--camera", "2026-06-24 09:12", "--real", "2026-06-24 10:40"]
    assert fix_clock.main(args + ["--dry-run"]) == 0
    assert not (tmp_path / "clock-fixed").exists()
    assert fix_clock.main(args) == 0
    out = tmp_path / "clock-fixed" / "Trip"
    times = [str(geotag.read_time(Image.open(out / n))[0]) for n in ("a.jpg", "b.jpg")]
    assert times == ["2026-06-24 10:40:00", "2026-06-25 01:18:07"]
    assert geotag.read_gps(Image.open(out / "a.jpg")) == geotag.read_gps(Image.open(a))
    assert Image.open(out / "a.jpg").tobytes() == Image.open(a).tobytes()
    assert open(a, "rb").read() == before


def test_only_the_chosen_parts_are_fetched(tmp_path, server):
    img = Image.open(photo(tmp_path / "a.jpg"))
    geotag.stamp(img, show_map=False, show_place=False, show_address=False)
    assert not server.calls                          # coordinates stay on this computer
    geotag.stamp(img, show_map=False)
    assert len(server.calls) == 1 and "reverse" in server.calls[0][0]


def test_everything_off_leaves_the_picture_unlabelled(tmp_path, server):
    img = Image.open(photo(tmp_path / "a.jpg"))
    out = geotag.stamp(img, show_map=False, show_place=False, show_address=False,
                       show_coords=False, show_time=False)
    assert out.tobytes() == img.convert("RGB").tobytes()
    assert not out.getexif()
