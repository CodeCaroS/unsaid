"use strict";
// Two lanes on one time axis: what is said above, what is shown below. The marked blocks below with
// nothing above them are the point of unsaid, so the gaps between the lanes are visible at a glance.
const lanes = document.getElementById("lanes");
const time = t => Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");

function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}

const ROW = 30;  // blocks are 24 px high: big enough to hit (WCAG 2.5.8)

function stack(items) {
  // Overlapping blocks go into extra rows instead of hiding each other
  const ends = [];
  return items.map(it => {
    let r = ends.findIndex(e => e <= it.start);
    if (r < 0) { r = ends.length; ends.push(0); }
    ends[r] = it.end;
    return {...it, row: r};
  });
}

function lane(name, items, dur, caption) {
  const wrap = el("div", undefined, "lane");
  wrap.append(el("span", name, "lane-name"));
  const track = el("div", undefined, "track");
  const placed = stack(items);
  const rows = Math.max(1, ...placed.map(p => p.row + 1));
  track.style.height = (rows * ROW + 6) + "px";
  for (const it of placed) {
    const b = el("button", undefined, "block " + it.cls);
    b.style.left = (100 * it.start / dur) + "%";
    const end = Math.min(it.end ?? it.start, dur);  // OCR can see a frame just past the reported duration
    b.style.width = Math.max(0.6, 100 * (end - it.start) / dur) + "%";
    b.style.top = (it.row * ROW + 3) + "px";
    const label = time(it.start) + "–" + time(it.end) + " · " + it.text;
    b.setAttribute("aria-label", label);
    const show = () => { caption.textContent = label; caption.className = "caption " + it.cls; };
    b.addEventListener("mouseenter", show); b.addEventListener("focus", show); b.addEventListener("click", show);
    track.append(b);
  }
  wrap.append(track);
  return wrap;
}

// The title and source come first; the timeline sits between them and the sections below
function place() {
  const article = document.querySelector("article.result");
  const first = article.querySelector("h2");
  if (first) article.insertBefore(lanes, first); else article.append(lanes);
}

// "Only on screen" lists the texts; the time each first appeared is in the JSON
function times(r) {
  const first = new Map();
  for (const s of r.screen_texts) if (s.start != null && !first.has(s.text)) first.set(s.text, s.start);
  document.querySelectorAll("ul.only li").forEach(li => {
    const t = first.get(li.textContent);
    if (t != null) li.prepend(el("span", time(t), "t"));
  });
}

async function draw() {
  const r = await fetch("/results/" + lanes.dataset.id + ".json").then(x => x.json());
  if (r.kind === "video") times(r);
  if (r.kind !== "video" || !r.duration) return;
  place();
  const dur = r.duration;
  const only = new Set(r.only_on_screen);
  const said = r.segments.map(s => ({start: s.start, end: s.end, text: s.text, cls: "said"}));
  // Busy lines (screen recordings, pages) are left out, unless they are a find: a silent screen recording
  // can consist of nothing else, and its finds belong on the timeline
  const shown = r.screen_texts.filter(s => s.start != null && (!s.busy || only.has(s.text))).map(s => ({
    start: s.start, end: s.end, text: s.text, cls: only.has(s.text) ? "only" : s.spoken ? "echo" : "other"}));
  if (!said.length && !shown.length) {
    lanes.append(el("p", "No timeline for this video: nothing was said, and nothing shown has a time.", "quiet"));
    lanes.querySelector(".legend").hidden = true;
    lanes.hidden = false;
    return;
  }
  const caption = el("p", "Point at or tab to a block to read it.", "caption quiet");
  const axis = el("div", undefined, "axis");
  const step = dur > 300 ? 60 : dur > 90 ? 30 : dur > 30 ? 10 : 5;
  for (let t = 0; t <= dur; t += step) {
    const tick = el("span", time(t)); tick.style.left = (100 * t / dur) + "%"; axis.append(tick);
  }
  const note = el("p", "The same content is listed below as text: what was only shown, with times, and the transcript.",
    "quiet small");
  lanes.append(lane("Said", said, dur, caption), lane("Shown", shown, dur, caption), axis, caption, note);
  lanes.hidden = false;
}

draw().catch(() => {});
