// Heatmap layouts and keys, shared by React, Vue, Svelte and enhance.js (Jinja); helpers.py has
// heatmap_layout with the same output for the macro, and tests/heatmap.test.js keeps the two equal.
// A layout is the table to draw: a caption, one header row, and rows of cells, each cell a key (what values
// is looked up by) and a name (what the cell is read as), or null for an empty slot. Presets lay out time:
//   year   weekdays × weeks, the month names over the weeks (keys "2026-03-12")
//   month  weeks × weekdays, like a calendar page (keys "2026-03-12")
//   week   the 7 days of a week × 24 hours (keys "2026-03-12T09")
//   day    24 hours × quarter hours (keys "2026-03-12T09:15")
//   years  years × 12 months (keys "2026-03")
// Without a preset, rows and columns are free labels (keys "Reading/Mon"), for anything that is not time.
// Dates are computed in UTC from ISO strings (calendar.js), so leap years, the length of each month and
// daylight saving time never shift a day. Hours are wall-clock hours, 24 a day: the hour skipped when summer
// time starts is still a cell, and the hour repeated when it ends is one cell.
import { isComposing } from "./keys.js";
import { DAY_NAMES, MONTH_NAMES, addDays, dayFromKey, dayLabel, monthWeeks, weekday, weekdayOrder, yearWeeks } from "./calendar.js";

export const HEATMAP_PRESETS = ["year", "month", "week", "day", "years"];
const pad = n => String(n).padStart(2, "0");
const HOURS = Array.from({ length: 24 }, (_, h) => pad(h));
const QUARTERS = ["00", "15", "30", "45"];
const short = name => name.slice(0, 3);
const parts = date => date.split("-").map(Number);

/** "9–15 March 2026", "30 March – 5 April 2026" or "29 December 2025 – 4 January 2026". */
export function dayRange(first, last, monthNames = MONTH_NAMES) {
  const [y1, m1, d1] = parts(first), [y2, m2, d2] = parts(last);
  if (y1 !== y2) return `${dayLabel(first, monthNames)} – ${dayLabel(last, monthNames)}`;
  if (m1 !== m2) return `${d1} ${monthNames[m1 - 1]} – ${d2} ${monthNames[m2 - 1]} ${y2}`;
  return `${d1}–${d2} ${monthNames[m2 - 1]} ${y2}`;
}

const label = (value, fallback) => (value && typeof value === "object" ? String(value.label ?? value.key ?? fallback) : String(value ?? fallback));
const keyOf = (value, fallback) => (value && typeof value === "object" ? String(value.key ?? value.label ?? fallback) : String(value ?? fallback));

/**
 * The table a Heatmap draws: { caption, head: [{ label, span }], rows: [{ label, cells: [{ key, label } | null] }],
 * nav ("columns", "rows" or "grid"), current ("date", "time" or "true": the aria-current value), keys (every key, in
 * date order for year and month, else in reading order) }. options: preset, label (what is tracked), year, month ("YYYY-MM"), date (ISO day, for week and
 * day), fromYear and toYear (years), start and end (ISO days, narrow the year), rows and columns (labels, or { key, label },
 * without a preset), weekStart (1 Monday, 0 Sunday), monthNames, dayNames.
 */
export function heatmapLayout({ preset = null, label: what = "", year, month, date, fromYear, toYear, start = null, end = null,
  rows = [], columns = [], weekStart = 1, monthNames = MONTH_NAMES, dayNames = DAY_NAMES } = {}) {
  // Years may come as text from a form or a URL: "2024" + 1 must not become "20241".
  year = year == null ? year : Number(year); fromYear = Number(fromYear); toYear = Number(toYear);
  const names = monthNames ?? MONTH_NAMES, days = dayNames ?? DAY_NAMES;
  const caption = period => (period ? (what ? `${what} ${period}` : period) : what);
  let out;
  if (preset === "year") {
    const grid = yearWeeks(year, weekStart, start, end);
    out = {
      caption: caption(String(year)), nav: "columns", current: "date",
      head: grid.months.map(m => ({ label: short(names[m.month - 1]), span: m.span })),
      rows: weekdayOrder(weekStart, days).map((name, row) => ({
        label: short(name), cells: grid.weeks.map(week => (week[row] ? { key: week[row], label: dayLabel(week[row], names) } : null)),
      })),
    };
  } else if (preset === "month") {
    const [y, m] = month.split("-").map(Number);
    out = {
      caption: caption(`${names[m - 1]} ${y}`), nav: "rows", current: "date",
      head: weekdayOrder(weekStart, days).map(name => ({ label: short(name), span: 1 })),
      rows: monthWeeks(month, weekStart).map(week => {
        const inside = week.filter(Boolean), a = parts(inside[0])[2], b = parts(inside.at(-1))[2];
        return { label: a === b ? String(a) : `${a}–${b}`, cells: week.map(d => (d ? { key: d, label: dayLabel(d, names) } : null)) };
      }),
    };
  } else if (preset === "week") {
    const first = addDays(date, -((weekday(date) - weekStart + 7) % 7));
    const week = Array.from({ length: 7 }, (_, i) => addDays(first, i));
    out = {
      caption: caption(dayRange(week[0], week[6], names)), nav: "grid", current: "time",
      head: HOURS.map(h => ({ label: h, span: 1 })),
      rows: week.map(d => ({
        label: `${short(days[weekday(d)])} ${parts(d)[2]}`,
        cells: HOURS.map(h => ({ key: `${d}T${h}`, label: `${days[weekday(d)]} ${dayLabel(d, names)}, ${h}:00` })),
      })),
    };
  } else if (preset === "day") {
    out = {
      caption: caption(dayLabel(date, names)), nav: "grid", current: "time",
      head: QUARTERS.map(q => ({ label: `:${q}`, span: 1 })),
      rows: HOURS.map(h => ({ label: h, cells: QUARTERS.map(q => ({ key: `${date}T${h}:${q}`, label: `${dayLabel(date, names)}, ${h}:${q}` })) })),
    };
  } else if (preset === "years") {
    const years = Array.from({ length: Math.max(0, toYear - fromYear + 1) }, (_, i) => fromYear + i);
    out = {
      caption: caption(fromYear === toYear ? String(fromYear) : `${fromYear}–${toYear}`), nav: "grid", current: "date",
      head: names.map(n => ({ label: short(n), span: 1 })),
      rows: years.map(y => ({ label: String(y), cells: names.map((n, i) => ({ key: `${String(y).padStart(4, "0")}-${pad(i + 1)}`, label: `${n} ${y}` })) })),
    };
  } else {
    out = {
      caption: caption(""), nav: "grid", current: "true",
      head: columns.map((c, i) => ({ label: label(c, i + 1), span: 1 })),
      rows: rows.map((r, ri) => ({
        label: label(r, ri + 1),
        cells: columns.map((c, ci) => ({ key: `${keyOf(r, ri + 1)}/${keyOf(c, ci + 1)}`, label: `${label(r, ri + 1)}, ${label(c, ci + 1)}` })),
      })),
    };
  }
  // Keys in reading order; by date where the arrows move by date, so the first key is the first day.
  out.keys = out.rows.flatMap(r => r.cells.filter(Boolean).map(c => c.key));
  if (out.nav !== "grid") out.keys.sort();
  return out;
}

/** A value's level: a whole number from 0 to levels - 1 (missing, negative or not a number is 0). */
export const heatmapLevel = (value, levels) => Math.max(0, Math.min(levels - 1, Math.trunc(Number(value ?? 0)) || 0));

/** The first Tab stop: the current cell when it is shown, else the first cell. */
export const heatmapStop = (layout, current) => (current != null && layout.keys.includes(current) ? current : layout.keys[0]);

/**
 * The key of the cell a key press moves to, or null. nav "columns" and "rows" move by date (calendar.js
 * dayFromKey: a day, a week, Home and End of the week, PageUp and PageDown by month); "grid" moves to the
 * next cell in that direction (empty slots skipped), Home and End to the ends of the row, Ctrl+Home and
 * Ctrl+End to the first and last cell. keys is the layout's keys, cells its rows of cells.
 */
export function heatmapFromKey(key, from, { nav = "grid", rows = [], keys = [], rtl = false, shift = false, ctrl = false, weekStart = 1 } = {}) {
  if (nav !== "grid") {
    if (ctrl) return null;
    const to = dayFromKey(key, from, { layout: nav, rtl, shift, weekStart });
    if (!to || keys.includes(to)) return to;
    // Home, End, PageUp and PageDown past the shown days stop at the nearest shown day (keys are sorted);
    // an arrow past the edge does not move.
    if (!["Home", "End", "PageUp", "PageDown"].includes(key)) return null;
    const near = to < from ? keys.find(k => k >= to) : keys.findLast(k => k <= to);
    return near && near !== from ? near : null;
  }
  let at = null;
  rows.forEach((r, ri) => r.cells.forEach((c, ci) => { if (c?.key === from) at = [ri, ci]; }));
  if (!at) return null;
  const cell = (ri, ci) => rows[ri]?.cells[ci] ?? null;
  const step = (dr, dc) => {
    for (let ri = at[0] + dr, ci = at[1] + dc; ri >= 0 && ri < rows.length && ci >= 0 && ci < (rows[ri]?.cells.length ?? 0); ri += dr, ci += dc) {
      if (cell(ri, ci)) return cell(ri, ci).key;
    }
    return null;
  };
  const ahead = rtl ? "ArrowLeft" : "ArrowRight", behind = rtl ? "ArrowRight" : "ArrowLeft";
  if (ctrl) return key === "Home" ? keys[0] ?? null : key === "End" ? keys.at(-1) ?? null : null;
  const row = rows[at[0]].cells.filter(Boolean);
  switch (key) {
    case ahead: return step(0, 1);
    case behind: return step(0, -1);
    case "ArrowDown": return step(1, 0);
    case "ArrowUp": return step(-1, 0);
    case "Home": return row[0].key;
    case "End": return row.at(-1).key;
    default: return null;
  }
}

/** For a keydown in a heatmap grid: the key to move to, or null. Prevents scrolling when it moves. */
export function heatmapFromEvent(event, grid, layout) {
  if (isComposing(event) || event.altKey || event.metaKey) return null;
  const from = event.target.closest?.("[data-key]")?.dataset.key;
  if (!from) return null;
  const rtl = getComputedStyle(grid).direction === "rtl";
  const to = heatmapFromKey(event.key, from, { nav: layout.nav, rows: layout.rows, keys: layout.keys, rtl, shift: event.shiftKey, ctrl: event.ctrlKey, weekStart: Number(grid.dataset.weekStart ?? 1) });
  if (!to) return null;
  event.preventDefault();
  return to;
}

const byKey = (root, key) => [...root.querySelectorAll("[data-key]")].find(c => c.dataset.key === key) ?? null;

/** Moves the roving tab stop to the cell of key and focuses it. Returns the cell. */
export function focusCell(grid, key) {
  const cell = byKey(grid, key);
  if (!cell) return null;
  for (const c of grid.querySelectorAll("[data-key]")) c.tabIndex = c === cell ? 0 : -1;
  cell.focus({ preventScroll: true });
  // Scroll it into view ourselves: the browser would stop at the scroller's edge, under the sticky row labels.
  const scroller = cell.closest(".jn-heatmap__scroll");
  if (scroller && scroller.scrollWidth > scroller.clientWidth) {
    const box = scroller.getBoundingClientRect(), at = cell.getBoundingClientRect();
    const labels = cell.closest("tr")?.querySelector(".jn-heatmap__row")?.getBoundingClientRect().width ?? 0;
    const rtl = getComputedStyle(scroller).direction === "rtl";
    const before = rtl ? box.right - labels - at.right : at.left - (box.left + labels), after = rtl ? at.left - box.left : box.right - at.right;
    if (before < 0) scroller.scrollLeft += rtl ? -before : before;
    else if (after < 0) scroller.scrollLeft += rtl ? after : -after;
  }
  cell.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  return cell;
}

/** Scrolls a sideways scrolling grid so the cell of key is in view, without moving focus or the page. */
export function revealCell(scroller, key) {
  const cell = scroller && byKey(scroller, key);
  if (!cell || scroller.scrollWidth <= scroller.clientWidth) return;
  const box = scroller.getBoundingClientRect(), at = cell.getBoundingClientRect();
  scroller.scrollLeft += at.left - box.left - (box.width - at.width) / 2;
}

/** Reads the layout back from a drawn grid (enhance.js): the same rows and keys the server drew. */
export function layoutFromGrid(grid) {
  const rows = [...grid.querySelectorAll("tbody tr")].map(tr => ({
    label: tr.querySelector("th")?.textContent ?? "",
    cells: [...tr.querySelectorAll("td")].map(td => { const b = td.querySelector("[data-key]"); return b ? { key: b.dataset.key, label: "" } : null; }),
  }));
  const nav = grid.dataset.nav ?? "grid", keys = rows.flatMap(r => r.cells.filter(Boolean).map(c => c.key));
  // Sorted by date where the arrows move by date, as heatmapLayout gives them.
  return { nav, rows, keys: nav === "grid" ? keys : keys.sort() };
}
