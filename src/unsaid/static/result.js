// The result page: joinery's Timeline with three lanes on one time axis, what is said, what is shown and
// also said or shown briefly, and what is only shown. The marked blocks in the last lane are the point of
// unsaid, so the gaps between the lanes are visible at a glance. Every block is a button: it shows its
// whole text below the timeline.
import { layoutTimeline } from "/joinery/behaviors/timeline.js";

const {el, clock} = unsaid;
const lanes = document.getElementById("lanes");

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
    if (t != null) li.prepend(el("span", clock(t), "t"));
  });
}

function timeline(duration, specs) {
  const {lanes: laid, ticks} = layoutTimeline({duration, lanes: specs});
  const box = el("section", undefined, "jn-timeline"); box.setAttribute("aria-label", "Said and shown");
  for (const lane of laid) {
    const wrap = el("div", undefined, "jn-timeline__lane");
    const name = el("p", undefined, "jn-timeline__name");
    const sw = el("span", undefined, "jn-timeline__swatch" + (lane.tone === "marker" ? " jn-timeline__swatch--marker" : ""));
    sw.setAttribute("aria-hidden", "true");
    name.append(sw, lane.label);
    const track = el("ul", undefined, "jn-timeline__track");
    track.setAttribute("aria-label", lane.label); track.dataset.rows = lane.rows;
    for (const e of lane.events) {
      const li = el("li", undefined, "jn-timeline__event");
      li.dataset.at = e.at; li.dataset.span = e.span; li.dataset.row = e.row;
      const b = el("button", undefined, "jn-timeline__block" + (lane.tone === "marker" ? " jn-timeline__block--marker" : ""));
      b.type = "button"; b.dataset.start = e.start; b.dataset.text = e.label + ": " + e.text;
      b.append(el("span", e.label + ": ", "jn-sr"), e.text);
      li.append(b); track.append(li);
    }
    wrap.append(name, track); box.append(wrap);
  }
  const axis = el("div", undefined, "jn-timeline__axis"); axis.setAttribute("aria-hidden", "true");
  for (const t of ticks) { const s = el("span", t.label, "jn-timeline__tick"); s.dataset.at = t.at; axis.append(s); }
  box.append(axis);
  return box;
}

async function draw() {
  const r = await fetch("/results/" + lanes.dataset.id + ".json").then(x => x.json());
  if (r.kind === "video") times(r);
  if (r.kind !== "video" || !r.duration) return;
  place();
  const dur = r.duration;
  // Speech recognition failed: nothing is known to be unsaid, so nothing goes into the last lane
  const unheard = Boolean(r.meta?.transcript_error);
  const only = new Set(unheard ? [] : r.only_on_screen);
  const clip = s => ({start: Math.min(s.start, dur), end: Math.min(s.end ?? s.start, dur), text: s.text});  // OCR can see a frame just past the end
  const said = r.segments.map(clip);
  // Busy lines (screen recordings, pages) are left out, unless they are a find: a silent screen recording
  // can consist of nothing else, and its finds belong on the timeline
  const seen = r.screen_texts.filter(s => s.start != null && (!s.busy || r.only_on_screen.includes(s.text)));
  const onlyShown = seen.filter(s => only.has(s.text)).map(clip);
  const shown = seen.filter(s => !only.has(s.text)).map(clip);
  if (!said.length && !seen.length) {
    lanes.append(el("p", "No timeline for this video: " + (unheard ? "its speech was not read" : "nothing was said") + ", and nothing shown has a time.", "quiet"));
    lanes.hidden = false;
    return;
  }
  const caption = el("p", "Tab to a block or click it to read it whole.", "caption quiet");
  caption.setAttribute("aria-hidden", "true");  // the block's own name says the same to screen readers
  const box = timeline(dur, [
    {label: "Said", events: said},
    {label: "Shown", events: shown},
    {label: "Only shown", tone: "marker", events: onlyShown},
  ]);
  const show = e => {
    const b = e.target.closest?.(".jn-timeline__block");
    if (b) { caption.textContent = b.dataset.text; caption.classList.toggle("only", b.classList.contains("jn-timeline__block--marker")); }
  };
  box.addEventListener("focusin", show); box.addEventListener("click", show); box.addEventListener("mouseover", show);
  const note = el("p", unheard ? "The speech of this video was not read, so anything shown may also have been said." : "Shown: on screen and also said (subtitles), or only briefly or on a page in the video. " +
    "The same content is listed below as text: what was only shown, with times, and the transcript.", "quiet small");
  lanes.append(box, caption, note);
  lanes.hidden = false;
}

draw().catch(() => {});
