# Photo Location Stamp

Label your photos with where they were taken. Phones save a GPS position inside
each photo. This tool reads it and adds a banner with a small map, the place
name, the address, the coordinates and the time.

| Before | After |
|---|---|
| ![Photo of a tower above a lake](docs/before.jpg) | ![The same photo with a location banner](docs/after.jpg) |

## Use it in your browser

Open <https://singhcodes-404.github.io/photo-location-stamp/> on a phone or a
computer. There is nothing to install.

![The page, with a list of photos, the labelled photo and the label settings](docs/page.jpg)

Add your photos, choose what each label shows, and save one photo or all of
them. Each photo keeps its own settings, or you can use the same ones for every
photo. If a photo has no location, search for the place or use where you are now.

The page does its work inside your browser, so the photos stay on your device.
To run it from your own copy of this folder, use `python3 app.py`.

## Install the terminal version

You need Python 3.8 or newer. Download this folder, open a terminal in it, then:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\pip install -r requirements.txt`.

## Use it from the terminal

Try it on the example photo:

```
.venv/bin/python geotag.py docs/before.jpg
```

On Windows, write `.venv\Scripts\python` instead of `.venv/bin/python`.

| To label | Give it |
|---|---|
| Some photos | `geotag.py one.jpg two.jpg` |
| A folder and everything in it | `geotag.py Holiday` |
| Every photo in the current folder | `geotag.py` |

Labelled copies are saved in `geotagged/`. Your originals are not changed, and
the copies do not carry the original's hidden metadata.

| Option | What it does |
|---|---|
| `--out FOLDER` | Save somewhere else |
| `--no-map`, `--no-place`, `--no-address`, `--no-coords`, `--no-time` | Leave out that part of the label |
| `--tz=+05:30` | Time zone to show if the photo does not store one |
| `--lang fr` | Language for place names |
| `--zoom 15` | Show a wider area on the map (default 17) |

## Good to know

- **"No GPS position saved in this photo"** usually means the photo came through
  a chat app, which removes the location. Use the original file. Some phones
  also remove it when a photo is picked in a browser. The page then lets you set
  the place yourself.
- **iPhone HEIC photos** open on the page only if your browser supports them. The
  terminal version needs JPEG.
- **Privacy.** To get the map and address, the photo's coordinates are sent to
  OpenStreetMap. The photo itself never leaves your computer. With the map,
  place name and address all switched off, nothing is sent.
- **Offline.** You still get a banner, with the coordinates and time only.
- **Large collections.** The free OpenStreetMap servers are for light use. The
  tool looks up one address per second and remembers the answers. Please read
  the [address](https://operations.osmfoundation.org/policies/nominatim/) and
  [map](https://operations.osmfoundation.org/policies/tiles/) rules before
  labelling hundreds of photos. To use another provider, set
  `PHOTO_STAMP_GEOCODER_URL`, `PHOTO_STAMP_TILE_URL` and
  `PHOTO_STAMP_ATTRIBUTION`.

## If the camera clock was wrong

Find one photo where you know the real time, then run:

```
.venv/bin/python fix_clock.py Holiday --camera "2026-06-24 09:12" --real "2026-06-24 10:40"
```

Every photo is moved by the same amount, so the gaps between them stay as
recorded. Corrected copies are saved in `clock-fixed/`, ready to label. Add
`--dry-run` to see the new times first.

## Tests

```
.venv/bin/pip install pytest
.venv/bin/python -m pytest
node --test tests/stamp.test.js
```

## Credits

Maps and addresses: © [OpenStreetMap](https://www.openstreetmap.org/copyright)
contributors, under the Open Database License.

Example photo: the Summer Palace in Beijing, by
[danielbuechele](https://www.flickr.com/photos/danielbuechele/6061409035/),
[CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), enlarged. Its
position was added by hand for this example and is approximate.

Code: [MIT](LICENSE).
