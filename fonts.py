"""Find a usable font on Linux, Windows or macOS, without any configuration."""
import os
import shutil
import subprocess
import sys
import unicodedata
from functools import lru_cache

from PIL import ImageFont

# (regular, bold) file names, best match first.
_PAIRS = [
    ("LiberationSans-Regular.ttf", "LiberationSans-Bold.ttf"),
    ("arial.ttf", "arialbd.ttf"),                      # Windows
    ("Arial.ttf", "Arial Bold.ttf"),                   # macOS
    ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"),
    ("NotoSans-Regular.ttf", "NotoSans-Bold.ttf"),
]
# Used only when a place name has letters the fonts above do not contain.
_WIDE = ["Nirmala.ttc", "Nirmala.ttf", "msyh.ttc", "segoeui.ttf",
         "Arial Unicode.ttf", "NotoSansCJK-Regular.ttc"]


def _font_dirs():
    home = os.path.expanduser("~")
    if sys.platform.startswith("win"):
        return [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                os.path.join(os.environ.get("LOCALAPPDATA", home),
                             "Microsoft", "Windows", "Fonts")]
    if sys.platform == "darwin":
        return ["/System/Library/Fonts/Supplemental", "/System/Library/Fonts",
                "/Library/Fonts", os.path.join(home, "Library", "Fonts")]
    return ["/usr/share/fonts", "/usr/local/share/fonts",
            os.path.join(home, ".local", "share", "fonts"),
            os.path.join(home, ".fonts")]


@lru_cache(maxsize=1)
def _index():
    """Map font file name -> full path, for every font folder on this system."""
    found = {}
    for root in _font_dirs():
        for folder, _, files in os.walk(root):
            for name in files:
                if name.lower().endswith((".ttf", ".otf", ".ttc")):
                    found.setdefault(name.lower(), os.path.join(folder, name))
    return found


@lru_cache(maxsize=2)
def find(bold=False):
    """Path of the font to use, or None to fall back to Pillow's built-in one."""
    override = os.environ.get("PHOTO_STAMP_FONT_BOLD" if bold else "PHOTO_STAMP_FONT")
    if override:
        return override
    index = _index()
    for regular, heavy in _PAIRS:
        if regular.lower() in index and heavy.lower() in index:
            return index[(heavy if bold else regular).lower()]
    return None


@lru_cache(maxsize=64)
def _load(path, size):
    if path is None:
        return ImageFont.load_default(size)
    return ImageFont.truetype(path, size)


@lru_cache(maxsize=4096)
def _has(font, char):
    """True if the font has a real glyph for this character."""
    if char.isspace():
        return True
    return bytes(font.getmask(char)) != bytes(font.getmask("\U0010ffff"))


def _covers(font, text):
    return all(_has(font, c) for c in set(text))


@lru_cache(maxsize=256)
def _fallback(text, size):
    """A font for letters the main font lacks, or None."""
    index = _index()
    paths = [index[n.lower()] for n in _WIDE if n.lower() in index]
    if shutil.which("fc-match"):
        codes = " ".join(sorted({f"{ord(c):x}" for c in text if not c.isspace()}))
        out = subprocess.run(["fc-match", "-s", "-f", "%{file}\n", f"sans:charset={codes}"],
                             capture_output=True, text=True)
        paths += out.stdout.splitlines()[:40]
    for path in paths:
        try:
            font = _load(path, size)
        except OSError:
            continue
        if _covers(font, text):
            return font
    return None


def load(size, bold=False):
    """The main font at `size` pixels."""
    return _load(find(bold), max(1, int(size)))


def runs(text, font):
    """Split `text` into (piece, font) so every letter can be drawn.

    Place names often mix scripts. Only the letters the main font lacks switch
    to another font, the rest of the line keeps its look.
    """
    pieces = []
    for c in text:
        if pieces and unicodedata.category(c) in ("Mn", "Mc", "Me", "Cf"):
            pieces[-1][0] += c          # vowel signs and accents stay with their letter
            continue
        ok = _has(font, c)
        if pieces and (pieces[-1][1] == ok or c.isspace()):
            pieces[-1][0] += c
        else:
            pieces.append([c, ok])
    return [(t, font if ok else _fallback(t, int(font.size)) or font) for t, ok in pieces]


def width(text, font):
    return sum(f.getlength(t) for t, f in runs(text, font))


def draw(canvas, x, baseline, text, font, fill):
    """Draw one line of text with its baseline at `baseline`."""
    for t, f in runs(text, font):
        canvas.text((x, baseline), t, fill=fill, font=f, anchor="ls")
        x += f.getlength(t)
