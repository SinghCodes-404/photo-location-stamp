"""The page is served from this computer. Its own code is tested in stamp.test.js."""
import threading
import urllib.error
import urllib.request

import pytest

import app


def test_only_the_page_is_served():
    s = app.serve()
    threading.Thread(target=s.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{s.server_address[1]}"
    try:
        for name in ("", "style.css", "stamp.js", "app.js", "before.jpg"):
            assert urllib.request.urlopen(f"{base}/{name}").status == 200
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(f"{base}/../geotag.py")
    finally:
        s.shutdown()
        s.server_close()
