# Photo Location Stamp

Label your photos with where they were taken. Phones save a GPS position inside
each photo. This tool reads it and adds a banner with a small map, the place
name, the address, the coordinates and the time.

| Before | After |
|---|---|
| ![Photo of a tower above a lake](docs/before.jpg) | ![The same photo with a location banner](docs/after.jpg) |

## Install

You need Python 3.8 or newer. Download this folder, open a terminal in it, then:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\pip install -r requirements.txt`.

## Use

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
| `--no-time` | Leave out the date and time |
| `--tz=+05:30` | Time zone to show if the photo does not store one |
| `--lang fr` | Language for place names |
| `--zoom 15` | Show a wider area on the map (default 17) |

## Good to know

- **"No GPS position saved in this photo"** usually means the photo came through
  a chat app, which removes the location. Use the original file.
- **JPEG only.** Convert iPhone HEIC photos to JPEG first.
- **Privacy.** To get the map and address, the photo's coordinates are sent to
  OpenStreetMap. The photo itself never leaves your computer.
- **Offline.** You still get a banner, with the coordinates and time only.
- **Large collections.** The free OpenStreetMap servers are for light use. The
  tool looks up one address per second and remembers the answers. Please read
  the [address](https://operations.osmfoundation.org/policies/nominatim/) and
  [map](https://operations.osmfoundation.org/policies/tiles/) rules before
  labelling hundreds of photos. To use another provider, set
  `PHOTO_STAMP_GEOCODER_URL`, `PHOTO_STAMP_TILE_URL` and
  `PHOTO_STAMP_ATTRIBUTION`.

## Setting times from folder names

`set_datetime.py` is a separate script that replaces the saved time in each
photo with one worked out from its folder, such as `2026-06-24/Morning_0900/`.
Only the start time comes from the folder. The gaps between photos are made up
(3 to 7 minutes), so the results are estimates, not a record of when each photo
was taken. It changes files in place, so work on copies and preview first with
`--dry-run`.

## Tests

```
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```

## Credits

Maps and addresses: © [OpenStreetMap](https://www.openstreetmap.org/copyright)
contributors, under the Open Database License.

Example photo: the Summer Palace in Beijing, by
[danielbuechele](https://www.flickr.com/photos/danielbuechele/6061409035/),
[CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), enlarged. Its
position was added by hand for this example and is approximate.

Code: [MIT](LICENSE).
