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
  track.style.height = (rows * 16 + 4) + "px";
  for (const it of placed) {
    const b = el("button", undefined, "block " + it.cls);
    b.style.left = (100 * it.start / dur) + "%";
    b.style.width = Math.max(0.6, 100 * (it.end - it.start) / dur) + "%";
    b.style.top = (it.row * 16 + 2) + "px";
    const label = time(it.start) + "–" + time(it.end) + " · " + it.text;
    b.setAttribute("aria-label", label);
    const show = () => { caption.textContent = label; caption.className = "caption " + it.cls; };
    b.addEventListener("mouseenter", show); b.addEventListener("focus", show); b.addEventListener("click", show);
    track.append(b);
  }
  wrap.append(track);
  return wrap;
}

async function draw() {
  const r = await fetch("/results/" + lanes.dataset.id + ".json").then(x => x.json());
  if (r.kind !== "video" || !r.duration) return;
  const dur = r.duration;
  const only = new Set(r.only_on_screen);
  const said = r.segments.map(s => ({start: s.start, end: s.end, text: s.text, cls: "said"}));
  const shown = r.screen_texts.filter(s => !s.busy && s.start != null).map(s => ({
    start: s.start, end: s.end, text: s.text, cls: only.has(s.text) ? "only" : s.spoken ? "echo" : "other"}));
  const caption = el("p", "Point at a block to read it. Marked: shown and never said.", "caption quiet");
  const axis = el("div", undefined, "axis");
  const step = dur > 300 ? 60 : dur > 90 ? 30 : dur > 30 ? 10 : 5;
  for (let t = 0; t <= dur; t += step) {
    const tick = el("span", time(t)); tick.style.left = (100 * t / dur) + "%"; axis.append(tick);
  }
  lanes.append(lane("said", said, dur, caption), lane("shown", shown, dur, caption), axis, caption);
  lanes.hidden = false;
}

draw().catch(() => {});
