"use strict";
/* Reads a photo's position and time, and draws the label. Everything happens in
   the browser. Only coordinates and place searches go to OpenStreetMap.
   The label follows the same layout as geotag.py. */
const Stamp = (() => {
  const MAP = 0.150, TITLE = 0.0200, BODY = 0.0145, GAP = 0.0070, MARGIN = 0.015;
  const TILE = 256, FONT = '"Liberation Sans", Arial, "Noto Sans", sans-serif';
  const CREDIT = "© OpenStreetMap contributors";
  const OSM = "https://nominatim.openstreetmap.org/";

  // -- reading the photo ----------------------------------------------------

  /* {gps: [lat, lon] or null, when: {y,mo,d,h,mi} or null, offset}. The same
     Exif block is found inside both JPEG and HEIC files. */
  function readExif(buffer) {
    const none = {gps: null, when: null, offset: ""}, b = new Uint8Array(buffer);
    for (let i = b.indexOf(0x45); i >= 0 && i < b.length - 14; i = b.indexOf(0x45, i + 1)) {
      if (b[i + 1] !== 0x78 || b[i + 2] !== 0x69 || b[i + 3] !== 0x66 || b[i + 4] || b[i + 5]) continue;
      const mark = String.fromCharCode(b[i + 6], b[i + 7]);
      if (mark !== "II" && mark !== "MM") continue;
      try {
        return parse(new DataView(buffer, i + 6), mark === "II");
      } catch (e) {
        return none;                        // damaged block
      }
    }
    return none;
  }

  function parse(v, little) {
    const u16 = o => v.getUint16(o, little), u32 = o => v.getUint32(o, little);
    const text = f => {
      let s = "";
      for (let i = 0; i < f.count; i++) s += String.fromCharCode(v.getUint8(f.at + i));
      return s.replace(/[\0 ]+$/, "");
    };
    const list = at => {
      const out = {};
      for (let i = 0, n = u16(at); i < n; i++) {
        const o = at + 2 + i * 12, type = u16(o + 2), count = u32(o + 4);
        const size = ({1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}[type] || 1) * count;
        out[u16(o)] = {count, at: size > 4 ? u32(o + 8) : o + 8};
      }
      return out;
    };
    const main = list(u32(4));
    const detail = main[0x8769] ? list(u32(main[0x8769].at)) : {};
    const place = main[0x8825] ? list(u32(main[0x8825].at)) : {};
    const degrees = f => !f || f.count < 3 ? NaN : [0, 1, 2].reduce((sum, i) =>
      sum + u32(f.at + i * 8) / u32(f.at + i * 8 + 4) / 60 ** i, 0);

    let lat = degrees(place[2]), lon = degrees(place[4]);
    if (place[1] && /^s/i.test(text(place[1]))) lat = -lat;
    if (place[3] && /^w/i.test(text(place[3]))) lon = -lon;
    const real = Math.abs(lat) <= 90 && Math.abs(lon) <= 180 &&
      (Math.abs(lat) > 1e-6 || Math.abs(lon) > 1e-6);   // 0, 0 is a placeholder

    const taken = detail[0x9003] ? [detail[0x9003], detail[0x9011]] : [main[0x0132], detail[0x9010]];
    const m = taken[0] && /^(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d)/.exec(text(taken[0]));
    const valid = m && +m[1] && +m[2] >= 1 && +m[2] <= 12 && +m[3] >= 1 && +m[3] <= 31;
    const offset = taken[1] ? text(taken[1]) : "";
    return {
      gps: real ? [lat, lon] : null,
      when: valid ? {y: +m[1], mo: +m[2], d: +m[3], h: +m[4], mi: +m[5]} : null,
      offset: /^[+-]\d\d:\d\d$/.test(offset) ? offset : "",
    };
  }

  function timeText({when: t, offset}, weekday) {
    if (!t) return "";
    const two = n => String(n).padStart(2, "0");
    const day = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"][
      new Date(Date.UTC(t.y, t.mo - 1, t.d)).getUTCDay()];
    return (weekday ? day + ", " : "") + `${two(t.d)}/${two(t.mo)}/${t.y} ` +
      `${two(t.h % 12 || 12)}:${two(t.mi)} ${t.h < 12 ? "AM" : "PM"}` + (offset ? ` GMT ${offset}` : "");
  }

  // -- OpenStreetMap ----------------------------------------------------------
  // Usage rules: https://operations.osmfoundation.org/policies/nominatim/
  // One request at a time, over a second apart, and no question asked twice.

  const answers = new Map(), tiles = new Map();
  let line = Promise.resolve(), last = 0;

  function ask(path, query) {
    const url = OSM + path + "?" + new URLSearchParams({format: "jsonv2", ...query});
    if (!answers.has(url)) {
      const job = line.then(async () => {
        await new Promise(r => setTimeout(r, Math.max(0, last + 1100 - Date.now())));
        try {
          const r = await fetch(url, {signal: AbortSignal.timeout(20000)});
          if (!r.ok) throw new Error(`address service answered ${r.status}`);
          return await r.json();
        } finally {
          last = Date.now();
        }
      });
      line = job.catch(() => {});
      answers.set(url, job);
      job.catch(() => answers.delete(url));
    }
    return answers.get(url);
  }

  async function lookUp([lat, lon], lang) {
    const r = await ask("reverse", {lat: lat.toFixed(4), lon: lon.toFixed(4), zoom: 18,
      addressdetails: 1, "accept-language": lang});
    if (!r.display_name) return {place: `${lat.toFixed(4)}, ${lon.toFixed(4)}`, address: ""};
    const a = r.address || {};
    const near = ["village", "town", "city", "suburb", "hamlet", "county", "municipality"].find(k => a[k]);
    const parts = [...new Set([a[near], a.state, a.country].filter(Boolean))];
    return {place: parts.join(", ") || r.display_name.split(",")[0], address: r.display_name};
  }

  async function search(text, lang) {
    const found = await ask("search", {q: text, limit: 5, "accept-language": lang});
    return found.map(r => ({name: r.display_name, gps: [Number(r.lat), Number(r.lon)]}));
  }

  function tile(z, x, y) {
    const key = `${z}/${x}/${y}`;
    if (!tiles.has(key)) {
      if (tiles.size > 150) tiles.delete(tiles.keys().next().value);
      const job = new Promise((done, fail) => {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => done(img);
        img.onerror = () => fail(new Error("map unavailable"));
        img.src = `https://tile.openstreetmap.org/${key}.png`;
      });
      tiles.set(key, job);
      job.catch(() => tiles.delete(key));
    }
    return tiles.get(key);
  }

  /* The tiles that cover a `view` pixel square around a point. */
  function tileGrid([lat, lon], view, zoom) {
    const n = 2 ** zoom, rad = Math.max(-85.05, Math.min(85.05, lat)) * Math.PI / 180;
    const left = Math.round((lon + 180) / 360 * n * TILE - view / 2);
    const top = Math.round((1 - Math.asinh(Math.tan(rad)) / Math.PI) / 2 * n * TILE - view / 2);
    const out = [];
    for (let x = Math.floor(left / TILE); x <= Math.floor((left + view - 1) / TILE); x++)
      for (let y = Math.floor(top / TILE); y <= Math.floor((top + view - 1) / TILE); y++)
        if (y >= 0 && y < n) out.push({x: ((x % n) + n) % n, y, dx: x * TILE - left, dy: y * TILE - top});
    return out;
  }

  async function loadMap(gps, view, zoom) {
    return Promise.all(tileGrid(gps, view, zoom).map(async t => ({...t, img: await tile(zoom, t.x, t.y)})));
  }

  // -- drawing ----------------------------------------------------------------

  function drawMap(c, x, y, size, view, parts) {
    c.save();
    c.beginPath();
    c.rect(x, y, size, size);
    c.clip();
    c.fillStyle = "#e6e6e6";
    c.fillRect(x, y, size, size);
    c.translate(x, y);
    const k = size / view;
    for (const t of parts) c.drawImage(t.img, t.dx * k, t.dy * k, TILE * k + 0.5, TILE * k + 0.5);

    const r = Math.max(7, size * 0.055), cx = size / 2, tip = size / 2, cy = tip - 1.75 * r;
    c.fillStyle = "#2574e8";
    c.beginPath();
    c.moveTo(cx - r * 0.82, cy + r * 0.55);
    c.lineTo(cx + r * 0.82, cy + r * 0.55);
    c.lineTo(cx, tip);
    c.fill();
    c.beginPath();
    c.arc(cx, cy, r, 0, 7);
    c.fill();
    c.fillStyle = "#fff";
    c.beginPath();
    c.arc(cx, cy, r * 0.38, 0, 7);
    c.fill();

    let px = Math.max(9, size * 0.052);
    do c.font = `${px}px ${FONT}`; while (c.measureText(CREDIT).width > size - 8 && (px -= 0.5) > 7);
    const pad = Math.max(2, px / 4), w = c.measureText(CREDIT).width, h = px + 2 * pad;
    c.fillRect(size - w - 2 * pad, size - h, size, h);
    c.fillStyle = "#3c3c3c";
    c.textAlign = "right";
    c.textBaseline = "middle";
    c.fillText(CREDIT, size - pad, size - h / 2);
    c.restore();
  }

  function wrap(c, text, width) {
    const lines = [];
    let cur = "";
    for (const word of text.split(/\s+/)) {
      const trial = cur ? `${cur} ${word}` : word;
      if (!cur || c.measureText(trial).width <= width) cur = trial;
      else { lines.push(cur); cur = word; }
    }
    return cur ? [...lines, cur] : lines;
  }

  /* Draw `photo` with its label. `limit` is {side} for a preview or {area} for
     devices that cannot hold very large pictures. Returns {canvas, notes}. */
  async function label(file, info, s, limit = {}) {
    const notes = [], {gps} = info;
    const on = part => Boolean(gps && s[part]);
    const bitmap = await decode(file), W = bitmap.width, H = bitmap.height;
    const unit = Math.max(W, H), side = Math.max(96, Math.round(unit * MAP));
    const view = Math.max(160, Math.min(320, side)), margin = Math.max(6, unit * MARGIN);

    let found = {place: "", address: ""}, map = null;
    const jobs = [];
    if (on("place") || on("address"))
      jobs.push(lookUp(gps, s.lang).then(r => { found = r; }, () => notes.push("address")));
    if (on("map"))
      jobs.push(loadMap(gps, view, s.zoom).then(r => { map = r; }, () => notes.push("map")));
    await Promise.all(jobs);

    const k = Math.min(1, (limit.side || Infinity) / unit, Math.sqrt((limit.area || Infinity) / (W * H)));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(W * k);
    canvas.height = Math.round(H * k);
    const c = canvas.getContext("2d");
    if (!c) throw new Error("This photo is too large for this browser.");
    c.imageSmoothingQuality = "high";
    c.fillStyle = "#fff";
    c.fillRect(0, 0, canvas.width, canvas.height);
    c.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    if (bitmap.close) bitmap.close();
    c.scale(canvas.width / W, canvas.height / H);

    const texts = [];
    if (on("place") && found.place) texts.push(found.place);
    if (on("address") && found.address) texts.push(found.address);
    if (on("coords")) texts.push(`Lat: ${gps[0].toFixed(6)}°  Long: ${gps[1].toFixed(6)}°`);
    if (gps && s.time && info.when) texts.push(timeText(info, true));
    if (!texts.length && !map) return {canvas, notes};

    const x = margin + (map ? side + margin : 0), gap = Math.max(3, unit * GAP);
    const lines = [];
    texts.forEach((text, i) => {              // the first line is the heading
      const font = i ? `${Math.max(11, unit * BODY)}px ${FONT}` : `bold ${Math.max(14, unit * TITLE)}px ${FONT}`;
      c.font = font;
      const m = c.measureText("Ag"), up = c.measureText("A").actualBoundingBoxAscent;
      for (const line of wrap(c, text, W - x - margin))
        lines.push({line, font, up, height: m.actualBoundingBoxAscent + m.actualBoundingBoxDescent});
    });
    const textH = Math.max(0, lines.reduce((sum, l) => sum + l.height + gap, 0) - gap);
    const banner = Math.min(H, Math.max(map ? side : 0, textH) + 2 * margin), top = H - banner;

    const shade = c.createLinearGradient(0, top, 0, H);
    for (let i = 0; i <= 16; i++) shade.addColorStop(i / 16, `rgba(0,0,0,${0.843 * (i / 16) ** 0.55})`);
    c.fillStyle = shade;
    c.fillRect(0, top, W, banner);
    if (map) drawMap(c, margin, H - margin - side, side, view, map);

    c.fillStyle = "#fff";
    c.textBaseline = "alphabetic";
    let y = top + (banner - textH) / 2;
    for (const l of lines) {
      c.font = l.font;
      c.fillText(l.line, x, y + l.up);
      y += l.height + gap;
    }
    return {canvas, notes};
  }

  async function decode(file) {
    try {
      return await createImageBitmap(file, {imageOrientation: "from-image"});
    } catch (e) {
      throw new Error("This browser cannot open that kind of photo. Try a JPEG.");
    }
  }

  function toJpeg(canvas, quality) {
    return new Promise((done, fail) => canvas.toBlob(blob => {
      canvas.width = canvas.height = 0;       // phones run out of memory otherwise
      if (blob) done(blob);
      else fail(new Error("This photo is too large for this browser."));
    }, "image/jpeg", quality));
  }

  // -- zip file, without compression because JPEGs are already compressed -----

  const crcTable = Uint32Array.from({length: 256}, (_, n) => {
    for (let i = 0; i < 8; i++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
    return n;
  });

  function crc32(bytes) {
    let c = -1;
    for (const b of bytes) c = crcTable[(c ^ b) & 255] ^ (c >>> 8);
    return ~c >>> 0;
  }

  /* files: [{name, bytes: Uint8Array}] -> list of parts for a Blob. */
  function zip(files) {
    const body = [], index = [];
    let at = 0;
    const record = (size, fields) => {
      const v = new DataView(new ArrayBuffer(size));
      for (const [o, n, value] of fields) n === 2 ? v.setUint16(o, value, true) : v.setUint32(o, value, true);
      return new Uint8Array(v.buffer);
    };
    for (const {name, bytes} of files) {
      const label = new TextEncoder().encode(name), crc = crc32(bytes), n = bytes.length;
      const shared = o => [[o, 2, 20], [o + 2, 2, 0x800], [o + 8, 2, 0x21], [o + 10, 4, crc],
        [o + 14, 4, n], [o + 18, 4, n], [o + 22, 2, label.length]];
      body.push(record(30, [[0, 4, 0x04034b50], ...shared(4)]), label, bytes);
      index.push(record(46, [[0, 4, 0x02014b50], [4, 2, 20], ...shared(6), [42, 4, at]]), label);
      at += 30 + label.length + n;
    }
    const size = index.reduce((sum, p) => sum + p.length, 0);
    return [...body, ...index, record(22, [[0, 4, 0x06054b50], [8, 2, files.length],
      [10, 2, files.length], [12, 4, size], [16, 4, at]])];
  }

  return {readExif, timeText, lookUp, search, tileGrid, label, decode, toJpeg, crc32, zip};
})();

if (typeof module !== "undefined") module.exports = Stamp;
