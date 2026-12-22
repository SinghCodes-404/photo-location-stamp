"use strict";
const $ = id => document.getElementById(id);
const PARTS = ["map", "place", "address", "coords", "time"];
const DEFAULTS = {map: 1, place: 1, address: 1, coords: 1, time: 1, zoom: 17, lang: "en"};
const form = $("settings"), agent = navigator.userAgent;
const touch = matchMedia("(pointer: coarse)").matches;
const apple = /iPhone|iPad/.test(agent) || (/Mac/.test(agent) && navigator.maxTouchPoints > 1);
const SAVE = touch ? {area: 16e6} : {};      // phones cannot hold larger pictures
const verb = touch ? "Save" : "Download";
const NO_PLACE = "This photo has no location saved in it. Phones and chat apps often remove it. You can set the place yourself.";
let photos = [], current = null, comparing = false, shown = 0, imageUrl = "";
let latest = {...DEFAULTS};           // new photos start with the last settings used
let work = Promise.resolve();         // one large picture in memory at a time

// Phones remove the location from photos picked as "images only". Android keeps
// it when any file is allowed, iPhones when HEIC is allowed.
if (/Android/.test(agent)) $("files").removeAttribute("accept");
else if (apple) $("files").accept = "image/heic,image/heif,image/jpeg";

const inTurn = job => (work = work.catch(() => {}).then(job));
const usable = () => photos.filter(p => p.gps);
const coords = p => p.gps ? p.gps.map(n => n.toFixed(6)).join(", ") : "";

function say(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

function button(className, onclick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = className;
  b.onclick = onclick;
  return b;
}

function draw() {
  const example = photos.every(p => p.example), many = usable().length;
  document.body.classList.toggle("example", example);
  $("count").textContent = example ? "Example photo" : `${photos.length} photo${photos.length > 1 ? "s" : ""}`;
  const inList = $("photos").contains(document.activeElement);
  $("photos").replaceChildren(...photos.map(p => {
    const li = document.createElement("li"), item = button(p.gps ? "item" : "item none", () => select(p));
    item.setAttribute("aria-current", p === current);
    const img = new Image(), text = document.createElement("span");
    const name = document.createElement("b"), sub = document.createElement("span");
    img.src = p.thumb;
    img.alt = "";
    name.textContent = p.name;
    sub.textContent = p.gps ? p.place || coords(p) : "No location saved";
    text.append(name, sub);
    item.append(img, text);
    li.append(item);
    if (!p.example) {
      const x = button("remove", () => remove(p));
      x.textContent = "×";
      x.setAttribute("aria-label", `Remove ${p.name}`);
      li.append(x);
    }
    return li;
  }));
  if (inList) document.querySelector("[aria-current=true]")?.focus({preventScroll: true});

  const p = current, ok = Boolean(p && p.gps), time = p ? Stamp.timeText(p, false) : "";
  $("find").hidden = !p || (ok && !p.finding);
  form.hidden = !ok || p.finding;
  $("why").textContent = ok ? "Pick a new place for this photo." : NO_PLACE;
  $("change").hidden = !ok || !p.manual;
  $("same").hidden = many < 2;
  $("download").disabled = $("compare").disabled = !ok;
  $("download").textContent = `${verb} this photo`;
  $("all").hidden = many < 2;
  $("all").textContent = `${verb} all ${many}`;
  if (!p) return;
  for (const part of PARTS) form.elements[part].checked = Boolean(p.settings[part]);
  form.elements.time.disabled = !time;
  form.elements.time.checked = Boolean(p.settings.time && time);
  form.elements.zoom.value = p.settings.zoom;
  form.elements.lang.value = p.settings.lang;
  $("name").textContent = p.name;
  $("d-place").textContent = p.place || "Looking it up";
  $("d-address").textContent = p.address || (p.place ? "None here" : "Looking it up");
  $("d-coords").textContent = coords(p);
  $("d-time").textContent = time || "Not saved in this photo";
}

async function show() {
  const p = current, turn = ++shown;
  if (!p) return;
  const original = comparing || !p.gps;
  $("compare").textContent = comparing ? "Show label" : "Show original";
  $("compare").setAttribute("aria-pressed", comparing);
  document.body.classList.add("working");
  say("");
  try {
    const none = {map: 0, place: 0, address: 0, coords: 0, time: 0};
    const made = await inTurn(async () => {
      if (turn !== shown) return null;       // a newer choice is waiting
      const {canvas, notes} = await Stamp.label(p.file, p, original ? none : {...p.settings}, {side: 1800});
      return {blob: await Stamp.toJpeg(canvas, 0.88), notes};
    });
    if (!made || turn !== shown) return;
    URL.revokeObjectURL(imageUrl);
    $("photo").src = imageUrl = URL.createObjectURL(made.blob);
    $("photo").alt = original ? p.name : `${p.name} with its location label`;
    if (made.notes.length)
      say(`The ${made.notes.join(" and ")} could not be loaded, so it is missing here. Check your connection, then choose the photo again.`);
  } catch (e) {
    if (turn === shown) say(e.message);
  } finally {
    if (turn === shown) document.body.classList.remove("working");
  }
}

async function lookUp(p) {
  // No lookup when both address lines are off: the coordinates stay here.
  if (!p.gps || !(p.settings.place || p.settings.address)) return;
  const key = `${p.gps} ${p.settings.lang}`;
  if (p.found === key) return;
  p.asked = key;
  let r;
  try {
    r = await Stamp.lookUp(p.gps, p.settings.lang);
  } catch (e) {
    r = {place: "Not available right now", address: "Not available right now"};
  }
  if (p.asked !== key) return;
  Object.assign(p, r, {found: /^Not available/.test(r.place) ? "" : key});
  draw();
}

function select(p) {
  if (p !== current) {
    $("results").replaceChildren();
    $("query").value = "";
  }
  current = p;
  comparing = false;
  draw();
  show();
  lookUp(p);
  // Moves only the list, so a phone does not jump back to the top of the page.
  const on = document.querySelector("[aria-current=true]").parentElement, list = $("photos");
  const a = on.getBoundingClientRect(), b = list.getBoundingClientRect();
  if (a.top < b.top || a.bottom > b.bottom) list.scrollTop += a.top - b.top - (b.height - a.height) / 2;
  if (a.left < b.left || a.right > b.right) list.scrollLeft += a.left - b.left - (b.width - a.width) / 2;
}

function remove(p) {
  const at = photos.indexOf(p);
  photos.splice(at, 1);
  if (!photos.length) return example();
  if (p === current) select(photos[Math.min(at, photos.length - 1)]);
  else draw();
}

async function read(file, name, extra = {}) {
  const info = Stamp.readExif(await file.arrayBuffer());
  const thumb = await inTurn(async () => {
    const {canvas} = await Stamp.label(file, {}, {}, {side: 240});
    const url = canvas.toDataURL("image/jpeg", 0.8);
    canvas.width = canvas.height = 0;
    return url;
  });
  return {file, name, thumb, ...info, place: "", address: "", settings: {...latest}, ...extra};
}

async function add(files) {
  const failed = [], label = $("add").textContent;
  let first = true;
  $("add").disabled = true;
  for (const [i, file] of files.entries()) {
    $("add").textContent = `Adding ${i + 1} of ${files.length}`;
    try {
      const p = await read(file, file.name || "photo.jpg");
      photos = [...photos.filter(q => !q.example), p];
      if (first) select(p);
      else draw();
      first = false;
    } catch (e) {
      failed.push(`${file.name}: ${e.message}`);
    }
  }
  $("add").disabled = false;
  $("add").textContent = label;
  if (failed.length) say(failed.slice(0, 3).join(" ") + (failed.length > 3 ? ` And ${failed.length - 3} more.` : ""));
  for (const p of [...photos]) await lookUp(p);
}

async function example() {
  try {
    const r = await fetch("before.jpg");
    if (!r.ok) throw new Error();
    const p = await read(await r.blob(), "summer-palace.jpg", {example: true});
    if (photos.length) return;             // photos were added in the meantime
    photos = [p];
    select(p);
  } catch (e) {
    say("The example photo could not be loaded. You can still add your own.");
  }
}

// -- setting a place by hand --------------------------------------------------

function setPlace(p, gps) {
  Object.assign(p, {gps, manual: true, finding: false, place: "", address: "", found: ""});
  $("results").replaceChildren();
  $("query").value = "";
  if (p === current) select(p);
  else draw();
}

$("find").addEventListener("submit", async e => {
  e.preventDefault();
  const p = current, text = $("query").value.trim();
  if (!text) return;
  $("results").textContent = "Searching";
  try {
    const found = await Stamp.search(text, p.settings.lang);
    if (p !== current) return;
    $("results").replaceChildren(...found.map(r => {
      const li = document.createElement("li"), b = button("", () => setPlace(p, r.gps));
      b.textContent = r.name;
      li.append(b);
      return li;
    }));
    if (!found.length) $("results").textContent = "Nothing found. Try a nearby town or a well known place.";
  } catch (err) {
    if (p === current) $("results").textContent = "The search did not answer. Check your connection and try again.";
  }
});

$("here").onclick = () => {
  const p = current;
  $("results").textContent = "Finding you";
  navigator.geolocation.getCurrentPosition(
    r => setPlace(p, [r.coords.latitude, r.coords.longitude]),
    () => { if (p === current) $("results").textContent = "Your location is not available. Allow it for this page, or search instead."; },
    {enableHighAccuracy: true, timeout: 15000});
};
$("change").onclick = () => { current.finding = true; draw(); $("query").focus(); };

// -- saving ---------------------------------------------------------------------

const labelled = p => inTurn(async () => {
  const {canvas, notes} = await Stamp.label(p.file, p, {...p.settings}, SAVE);
  if (notes.length) throw new Error(`The ${notes.join(" and ")} for ${p.name} could not be loaded. Check your connection and try again.`);
  return Stamp.toJpeg(canvas, 0.92);
});

function names(list) {
  const used = new Set();
  return list.map(p => {
    const stem = p.name.replace(/\.[^.]*$/, "") + "-labelled";
    let name = `${stem}.jpg`;
    for (let n = 2; used.has(name.toLowerCase()); n++) name = `${stem}-${n}.jpg`;
    used.add(name.toLowerCase());
    return name;
  });
}

/* iPhones save to Photos through the share sheet. Everything else downloads. */
async function hand(files) {
  if (apple && navigator.canShare?.({files})) {
    try {
      return await navigator.share({files});
    } catch (e) {
      if (e.name === "AbortError") return;  // closed by the person
    }
  }
  let file = files[0];
  if (files.length > 1) {
    const parts = await Promise.all(files.map(async f => ({name: f.name, bytes: new Uint8Array(await f.arrayBuffer())})));
    file = new File(Stamp.zip(parts), "labelled-photos.zip", {type: "application/zip"});
  }
  const link = document.createElement("a");
  link.href = URL.createObjectURL(file);
  link.download = file.name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 60000);
}

async function save(b, list) {
  const name = names(list), files = [];
  $("download").disabled = $("all").disabled = true;
  say("");
  try {
    for (const [i, p] of list.entries()) {
      b.textContent = list.length > 1 ? `Preparing ${i + 1} of ${list.length}` : "Preparing";
      files.push(new File([await labelled(p)], name[i], {type: "image/jpeg"}));
    }
    await hand(files);
  } catch (e) {
    say(e.message);
  }
  $("all").disabled = false;
  draw();
}

$("download").onclick = () => save($("download"), [current]);
$("all").onclick = () => save($("all"), usable());

// -- everything else --------------------------------------------------------------

form.addEventListener("change", () => {
  const p = current, f = form.elements;
  for (const part of PARTS) if (!f[part].disabled) p.settings[part] = f[part].checked ? 1 : 0;
  p.settings.zoom = Number(f.zoom.value);
  p.settings.lang = f.lang.value;
  latest = {...p.settings};
  comparing = false;
  show();
  lookUp(p);
});
form.addEventListener("submit", e => e.preventDefault());
$("same").onclick = async () => {
  for (const p of photos) p.settings = {...current.settings};
  $("same").textContent = "Done, every photo uses these";
  setTimeout(() => { $("same").textContent = "Use these settings for every photo"; }, 2500);
  for (const p of [...photos]) await lookUp(p);
};
$("message").onclick = () => say("");
$("compare").onclick = () => { comparing = !comparing; show(); };
$("add").onclick = () => $("files").click();
$("files").onchange = e => { const f = [...e.target.files]; e.target.value = ""; if (f.length) add(f); };

$("photos").addEventListener("keydown", e => {
  const step = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[e.key];
  const next = step && photos[photos.indexOf(current) + step];
  if (!next) return;
  e.preventDefault();
  select(next);
});

let depth = 0;
const hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
addEventListener("dragenter", e => { if (hasFiles(e)) { depth++; $("cover").hidden = false; } });
addEventListener("dragleave", e => { if (hasFiles(e) && --depth <= 0) { depth = 0; $("cover").hidden = true; } });
addEventListener("dragover", e => { if (hasFiles(e)) e.preventDefault(); });
addEventListener("drop", e => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  depth = 0;
  $("cover").hidden = true;
  const files = [...e.dataTransfer.files];
  if (files.length && !$("add").disabled) add(files);
});

if (touch) $("add").textContent = "Add photos";
example();
