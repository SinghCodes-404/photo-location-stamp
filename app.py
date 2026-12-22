#!/usr/bin/env python3
"""Open the photo stamp page from this computer.

    python3 app.py

The page does all its work inside the browser. This only hands it the files in
docs/, and only to this computer.
"""
import argparse
import os
import webbrowser
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

SITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


def serve(port=0):
    return ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=SITE))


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
    if not args.no_browser:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
