// Timeline lanes: pure layout shared by every renderer, plus the step that turns data-* into CSS variables.
// layoutTimeline({ duration, lanes }) sorts each lane's events by start, gives every event a row so that
// overlapping events stack, and returns the time-axis ticks. Positions are fractions of the duration.

const clamp = v => Math.min(1, Math.max(0, v));
const round = v => Math.round(v * 10000) / 10000;

const STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200];
// Events shorter than this share of the duration still get a block wide enough to hit (24 px target); for
// stacking they count as this long, so two short events next to each other never overlap on screen.
export const MIN_SHARE = 0.03;

/** 0:07, 1:05:09. Seconds, rounded down. */
export function formatTime(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${r}` : `${m}:${r}`;
}

/** Ticks for the axis: at most about eight, on round steps. */
export function ticks(duration) {
  const d = Math.max(0, Number(duration) || 0);
  if (!d) return [];
  const step = STEPS.find(s => d / s <= 8) ?? Math.ceil(d / 8);
  const out = [];
  for (let t = 0; t <= d + 1e-9; t += step) out.push({ at: round(t / d), time: t, label: formatTime(t) });
  return out;
}


// rangeLabel words each event's span for screen readers: "{start} to {end}".
export function layoutTimeline({ duration, lanes = [], rangeLabel = "{start} to {end}" }) {
  const d = Math.max(Number(duration) || 0, 1e-9);
  return {
    ticks: ticks(duration),
    lanes: lanes.map(lane => {
      const ends = []; // end (as a share) of the last event in each row
      const events = [...(lane.events ?? [])]
        .map(e => ({ ...e, start: Number(e.start) || 0, end: Math.max(Number(e.end) || 0, Number(e.start) || 0) }))
        .sort((a, b) => a.start - b.start || a.end - b.end)
        .map(e => {
          const at = clamp(e.start / d), span = clamp(e.end / d) - at;
          const reach = at + Math.max(span, MIN_SHARE);
          let row = ends.findIndex(end => end <= at);
          if (row === -1) { row = ends.length; ends.push(reach); } else ends[row] = reach;
          return { ...e, at: round(at), span: round(span), row, label: rangeLabel.replace(/\{(start|end)\}/g, (m, k) => formatTime(e[k])) };
        });
      return { ...lane, events, rows: Math.max(1, ends.length) };
    }),
  };
}

/** Copies data-at / data-span / data-row / data-rows into CSS variables (CSSOM, so a strict CSP allows it). */
export function placeTimeline(root) {
  if (!root) return;
  for (const el of root.querySelectorAll("[data-at]")) {
    el.style.setProperty("--jn-at", el.dataset.at);
    if (el.dataset.span !== undefined) el.style.setProperty("--jn-span", el.dataset.span);
    if (el.dataset.row !== undefined) el.style.setProperty("--jn-row", el.dataset.row);
  }
  for (const el of root.querySelectorAll("[data-rows]")) el.style.setProperty("--jn-rows", el.dataset.rows);
}
