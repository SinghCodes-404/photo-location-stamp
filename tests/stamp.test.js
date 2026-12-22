// Run with: node --test tests/stamp.test.js
const test = require("node:test"), assert = require("node:assert"), fs = require("node:fs"), path = require("node:path");
const Stamp = require("../docs/stamp.js");
const load = f => { const b = fs.readFileSync(path.join(__dirname, f)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };

/* A small Exif block, in either byte order. */
function exif(little, {lat = [51, 30, 20], ns = "N", lon = [0, 4, 31], ew = "W", den = 1, taken = "2024:08:15 15:47:00"} = {}) {
  const v = new DataView(new ArrayBuffer(400));
  const u16 = (o, n) => v.setUint16(o, n, little), u32 = (o, n) => v.setUint32(o, n, little);
  const text = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt()));
  const field = (o, tag, type, count, value) => { u16(o, tag); u16(o + 2, type); u32(o + 4, count); typeof value === "string" ? text(o + 8, value) : u32(o + 8, value); };
  text(20, "Exif"); text(26, little ? "II" : "MM"); // 20 bytes of other data come first
  const T = 26; u16(T + 2, 42); u32(T + 4, 8);
  u16(T + 8, 2); field(T + 10, 0x8769, 4, 1, 50); field(T + 22, 0x8825, 4, 1, 80);
  u16(T + 50, 1); field(T + 52, 0x9003, 2, 20, 150); text(T + 150, taken);
  u16(T + 80, 4); field(T + 82, 1, 2, 2, ns); field(T + 94, 2, 5, 3, 180); field(T + 106, 3, 2, 2, ew); field(T + 118, 4, 5, 3, 210);
  lat.forEach((n, i) => { u32(T + 180 + i * 8, n); u32(T + 184 + i * 8, den); });
  lon.forEach((n, i) => { u32(T + 210 + i * 8, n); u32(T + 214 + i * 8, den); });
  return v.buffer;
}

test("reads position and time in both byte orders", () => {
  for (const little of [true, false]) {
    const r = Stamp.readExif(exif(little, {ns: "S"}));
    assert.ok(Math.abs(r.gps[0] + 51.505556) < 1e-5 && Math.abs(r.gps[1] + 0.075278) < 1e-5);
    assert.equal(Stamp.timeText(r, true), "Thursday, 15/08/2024 03:47 PM");
  }
});

test("reads the example photo", () => {
  const [lat, lon] = Stamp.readExif(load("../docs/before.jpg")).gps;
  assert.ok(Math.abs(lat - 39.99985) < 1e-4 && Math.abs(lon - 116.26965) < 1e-4);
});

test("unusable positions and damaged files are treated as no location", () => {
  for (const bad of [{lat: [0, 0, 0], lon: [0, 0, 0]}, {lat: [95, 0, 0]}, {den: 0}])
    assert.equal(Stamp.readExif(exif(true, bad)).gps, null);
  assert.equal(Stamp.readExif(exif(true).slice(0, 60)).gps, null);
  assert.equal(Stamp.readExif(new ArrayBuffer(0)).gps, null);
});

test("only the map tiles that are drawn are requested", () => {
  const tiles = Stamp.tileGrid([51.50556, -0.07528], 160, 17);
  assert.ok(tiles.length <= 4);
  for (const t of tiles) assert.ok(t.dx < 160 && t.dx > -256 && t.dy < 160 && t.dy > -256);
  assert.ok(Stamp.tileGrid([0, 180], 320, 3).every(t => t.x >= 0 && t.x < 8)); // across the date line
});

test("checksum used in the zip file is right", () => {
  assert.equal(Stamp.crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
});
