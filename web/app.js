"use strict";
const $ = id => document.getElementById(id);
const PARTS = ["map", "place", "address", "coords", "time"];
const DEFAULTS = {map: 1, place: 1, address: 1, coords: 1, time: 1, zoom: 17, lang: "en"};
const form = $("settings");
let photos = [], current = null, comparing = false, shown = 0, imageUrl = "";
let latest = {...DEFAULTS};           // new photos start with the last settings used

async function call(url, options = {}) {
  let r;
  try {
    r = await fetch(url, {...options, headers: {"X-Photo-Stamp": "1"}});
  } catch (e) {
    throw new Error("The photo stamp program has stopped. Start it again.");
  }
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Something went wrong.");
  return r;
}

function say(text) {
  $("message").textContent = text;
  $("message").hidden = !text;
}

const query = p => new URLSearchParams(p.settings);
const usable = () => photos.filter(p => p.coords);

function draw() {
  const real = photos.filter(p => !p.example).length;
  $("count").textContent = real ? `${real} photo${real > 1 ? "s" : ""}` : "Example photo";
  const inList = $("photos").contains(document.activeElement);
  $("photos").replaceChildren(...photos.map(p => {
    const li = document.createElement("li");
    const item = document.createElement("button");
    item.type = "button";
    item.className = p.coords ? "item" : "item none";
    item.setAttribute("aria-current", p === current);
    const img = new Image();
    img.src = `photos/${p.id}/thumb`;
    img.alt = "";
    const text = document.createElement("span"), name = document.createElement("b");
    const sub = document.createElement("span");
    name.textContent = p.name;
    sub.textContent = p.coords ? p.place || p.coords : "No location saved";
    text.append(name, sub);
    item.append(img, text);
    item.onclick = () => select(p);
    const x = document.createElement("button");
    x.type = "button";
    x.className = "remove";
    x.textContent = "×";
    x.setAttribute("aria-label", `Remove ${p.name}`);
    x.onclick = () => remove(p);
    li.append(item, x);
    return li;
  }));
  if (inList) document.querySelector("[aria-current=true]")?.focus({preventScroll: true});
  const p = current, ok = Boolean(p && p.coords);
  for (const el of form.elements) el.disabled = !ok;
  form.elements.time.disabled = !ok || !p.time;
  $("same").hidden = usable().length < 2;
  $("download").disabled = $("compare").disabled = !ok;
  $("all").hidden = usable().length < 2;
  $("all").textContent = `Download all ${usable().length} photos`;
  if (!p) return;
  for (const part of PARTS) form.elements[part].checked = Boolean(p.settings[part]);
  form.elements.time.checked = Boolean(p.settings.time && p.time);
  form.elements.zoom.value = p.settings.zoom;
  form.elements.lang.value = p.settings.lang;
  $("name").textContent = p.name;
  $("d-place").textContent = p.place || (ok ? "Looking it up" : "Unknown");
  $("d-address").textContent = p.address || (ok ? "Looking it up" : "Unknown");
  $("d-coords").textContent = p.coords || "Not saved in this photo";
  $("d-time").textContent = p.time || "Not saved in this photo";
}

async function show() {
  const p = current, turn = ++shown;
  if (!p) return;
  const original = comparing || !p.coords;
  $("compare").textContent = comparing ? "Show label" : "Show original";
  $("compare").setAttribute("aria-pressed", comparing);
  document.body.classList.add("working");
  say(p.coords ? "" : "This photo has no location saved in it. Photos sent through chat apps usually lose it, so try the original file.");
  try {
    const r = await call(original ? `photos/${p.id}/original` : `photos/${p.id}/preview?${query(p)}`);
    const blob = await r.blob();
    if (turn !== shown) return;
    URL.revokeObjectURL(imageUrl);
    $("photo").src = imageUrl = URL.createObjectURL(blob);
    $("photo").alt = original ? p.name : `${p.name} with its location label`;
    if (r.headers.get("X-Incomplete"))
      say("The map or address could not be loaded, so it is missing here. Check your connection, then click the photo again.");
  } catch (e) {
    if (turn === shown) say(e.message);
  } finally {
    if (turn === shown) document.body.classList.remove("working");
  }
}

async function lookUp(p) {
  // No lookup when both address lines are off: the coordinates stay here.
  if (!p.coords || !(p.settings.place || p.settings.address) || p.found === p.settings.lang) return;
  const lang = p.settings.lang;
  try {
    const r = await (await call(`photos/${p.id}/place?lang=${lang}`)).json();
    if (p.settings.lang !== lang) return;
    Object.assign(p, r, {found: lang});
  } catch (e) {
    p.place = p.address = "Not available right now";
  }
  draw();
}

function select(p) {
  current = p;
  comparing = false;
  draw();
  show();
  if (p) lookUp(p);
  const on = document.querySelector("[aria-current=true]");
  if (on) on.scrollIntoView({block: "nearest", inline: "nearest"});
}

function enter(info) {
  const p = {...info, place: "", address: "", settings: {...latest}};
  photos.push(p);
  return p;
}

async function remove(p) {
  const at = photos.indexOf(p);
  photos.splice(at, 1);
  call(`photos/${p.id}`, {method: "DELETE"}).catch(() => {});
  if (!photos.length) return example();
  if (p === current) select(photos[Math.min(at, photos.length - 1)]);
  else draw();
}

async function add(files) {
  const failed = [];
  let first = null;
  $("add").disabled = true;
  for (const [i, file] of files.entries()) {
    $("add").textContent = `Adding ${i + 1} of ${files.length}`;
    try {
      const r = await call(`photos?name=${encodeURIComponent(file.name)}`, {method: "POST", body: file});
      const p = enter(await r.json());
      if (!first) {
        first = p;
        for (const old of photos.filter(q => q.example)) {
          photos.splice(photos.indexOf(old), 1);
          call(`photos/${old.id}`, {method: "DELETE"}).catch(() => {});
        }
        select(p);
      } else draw();
    } catch (e) {
      failed.push(`${file.name}: ${e.message}`);
    }
  }
  $("add").disabled = false;
  $("add").textContent = "Add or drop photos";
  if (failed.length) say(failed.slice(0, 3).join(" ") + (failed.length > 3 ? ` And ${failed.length - 3} more.` : ""));
  for (const p of [...photos]) await lookUp(p);
}

async function example() {
  try {
    select(enter(await (await call("example", {method: "POST", body: ""})).json()));
  } catch (e) {
    current = null;
    draw();
    say(e.message);
  }
}

async function save(button, url, options, name) {
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Preparing";
  say("");
  try {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await (await call(url, options)).blob());
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  } catch (e) {
    say(e.message);
  }
  button.textContent = label;
  button.disabled = false;
  draw();
}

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
$("compare").onclick = () => { comparing = !comparing; show(); };
$("download").onclick = () => save($("download"), `photos/${current.id}/download?${query(current)}`, {},
  current.name.replace(/\.[^.]*$/, "") + "-labelled.jpg");
$("all").onclick = () => save($("all"), "zip", {
  method: "POST", body: JSON.stringify(usable().map(p => ({id: p.id, ...p.settings}))),
}, "labelled-photos.zip");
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

example();
