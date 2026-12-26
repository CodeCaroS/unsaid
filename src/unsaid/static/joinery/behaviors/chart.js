// Charts: the numbers behind BarChart, LineChart and Sparkline, shared by React, Vue, Svelte and the Python
// package (helpers.py repeats them, the parity test keeps them equal). Everything is drawn as SVG
// attributes (width, points), never as style attributes, so the charts work under a strict CSP.
const round = v => Math.round(v * 10000) / 10000;

/** Bars: each value as a share of max (the largest value by default), 0 to 100. Negative values count as 0. */
export function barLayout(data = [], max) {
  const top = max ?? Math.max(0, ...data.map(d => d.value));
  return data.map(d => ({ ...d, width: top > 0 ? round(Math.min(Math.max(d.value, 0), top) / top * 100) : 0 }));
}

/** The range a line is drawn in: min and max of the values unless given. */
export function lineRange(values = [], { min, max } = {}) {
  if (!values.length) return { min: min ?? 0, max: max ?? 0 };
  return { min: min ?? Math.min(...values), max: max ?? Math.max(...values) };
}

/**
 * Points for an SVG polyline over a width x height box: the first value at the left edge, the last at the
 * right, higher values further up. A single value, or values that are all equal, sit in the middle.
 */
export function linePoints(values = [], { width = 100, height = 40, min, max } = {}) {
  if (!values.length) return "";
  const r = lineRange(values, { min, max });
  const span = r.max - r.min;
  return values.map((v, i) => {
    const x = values.length === 1 ? width / 2 : (i / (values.length - 1)) * width;
    const y = span > 0 ? height - ((Math.min(Math.max(v, r.min), r.max) - r.min) / span) * height : height / 2;
    return `${round(x)},${round(y)}`;
  }).join(" ");
}

/**
 * LineChart's points, one at a time (#197). The track over the line is one Tab stop (role=slider): arrow keys
 * move between points, Home and End to the first and last; pointing or tapping picks the nearest point. The
 * chosen point gets a guide line, a dot and a tooltip with its label and value, read from the chart's own
 * data table, so the frameworks and the server render nothing extra. The tooltip sits above the plot (it
 * never covers the line), stays while the pointer is over the track (WCAG 1.4.13) and Escape hides it.
 * createLineChart(root) takes a .jn-chart--line and returns { refresh(), destroy() }.
 */
export function createLineChart(root) {
  const track = root.querySelector(".jn-chart__track");
  const svg = root.querySelector(".jn-chart__svg");
  if (!track || !svg) return { refresh() {}, destroy() {} };
  const tip = root.querySelector(".jn-chart__tip");
  const guide = root.querySelector(".jn-chart__guide");
  const dot = root.querySelector(".jn-chart__dot");
  const listeners = [];
  const on = (el, type, fn) => { el.addEventListener(type, fn); listeners.push([el, type, fn]); };
  let points = [], hover = false;

  const read = () => {
    const xy = (root.querySelector(".jn-chart__line")?.getAttribute("points") ?? "").trim().split(/\s+/).filter(Boolean).map(p => p.split(",").map(Number));
    const rows = [...root.querySelectorAll(".jn-chart__table tbody tr")];
    points = xy.map(([x, y], i) => ({ x, y, text: `${rows[i]?.querySelector("th")?.textContent ?? ""}: ${rows[i]?.querySelector("td")?.textContent ?? ""}` }));
  };
  const index = () => Number(track.getAttribute("aria-valuenow") ?? points.length - 1);
  const show = i => {
    const p = points[i];
    if (!p) return;
    track.setAttribute("aria-valuenow", String(i));
    track.setAttribute("aria-valuetext", p.text);
    for (const line of [guide, dot]) line?.setAttribute("x1", String(p.x)), line?.setAttribute("x2", String(p.x));
    dot?.setAttribute("y1", String(p.y)); dot?.setAttribute("y2", String(p.y));
    if (tip) {
      tip.textContent = p.text;
      tip.dataset.side = p.x < 15 ? "start" : p.x > 85 ? "end" : "middle";
      tip.style.setProperty("--jn-chart-x", String(p.x)); // CSSOM, allowed under a strict CSP
    }
    track.dataset.active = "";
  };
  const hide = () => { delete track.dataset.active; };
  const nearest = event => {
    const box = track.getBoundingClientRect();
    let share = box.width ? (event.clientX - box.left) / box.width : 0;
    if (getComputedStyle(track).direction === "rtl") share = 1 - share;
    return points.length < 2 ? 0 : Math.round(Math.min(Math.max(share, 0), 1) * (points.length - 1));
  };

  read();
  on(track, "focus", () => show(index()));
  on(track, "blur", () => { if (!hover) hide(); });
  on(track, "pointermove", event => { hover = true; show(nearest(event)); });
  on(track, "pointerdown", event => { show(nearest(event)); });
  on(track, "pointerleave", event => { hover = false; if (event.pointerType === "mouse" && document.activeElement !== track) hide(); });
  on(track, "keydown", event => {
    const rtl = getComputedStyle(track).direction === "rtl";
    const last = points.length - 1, i = index();
    const to = { ArrowRight: rtl ? i - 1 : i + 1, ArrowLeft: rtl ? i + 1 : i - 1, ArrowUp: i + 1, ArrowDown: i - 1, Home: 0, End: last }[event.key];
    if (event.key === "Escape") { if (track.dataset.active !== undefined) { event.preventDefault(); hide(); } return; }
    if (to === undefined || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    show(Math.min(Math.max(to, 0), last));
  });
  // A tap elsewhere closes a tooltip opened by a tap.
  const outside = event => { if (!root.contains(event.target) && document.activeElement !== track) hide(); };
  on(document, "pointerdown", outside);

  return {
    refresh() { read(); if (track.dataset.active !== undefined) show(Math.min(index(), points.length - 1)); },
    destroy() { for (const [el, type, fn] of listeners) el.removeEventListener(type, fn); },
  };
}
