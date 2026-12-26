// Calendar math and keys shared by Heatmap (its year and month presets) and Calendar in React, Vue, Svelte and enhance.js (Jinja);
// packages/python/src/joinery/helpers.py has the same layout functions for the macros. Dates are ISO
// strings ("2026-03-12") and are computed in UTC, so the time zone of the browser or server never moves a
// day. Names default to English; pass monthNames and dayNames for another language (the same list on the
// server and in the browser, so the HTML matches).
import { isComposing } from "./keys.js";

export const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
// Sunday first, as Date.getUTCDay() counts.
export const DAY_NAMES = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

const pad = n => String(n).padStart(2, "0");
export const iso = (y, m, d) => `${String(y).padStart(4, "0")}-${pad(m)}-${pad(d)}`;
const toTime = date => { const [y, m, d] = date.split("-").map(Number); return Date.UTC(y, m - 1, d); };
const fromTime = t => { const d = new Date(t); return iso(d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate()); };
export const addDays = (date, n) => fromTime(toTime(date) + n * 86400000);
export const weekday = date => new Date(toTime(date)).getUTCDay();
const daysIn = (y, m) => new Date(Date.UTC(y, m, 0)).getUTCDate();
/** The same day n months later, kept inside the shorter month (31 January + 1 month = 28 February). */
export function addMonths(date, n) {
  const [y, m, d] = date.split("-").map(Number);
  const total = y * 12 + (m - 1) + n, ny = Math.floor(total / 12), nm = total % 12 + 1;
  return iso(ny, nm, Math.min(d, daysIn(ny, nm)));
}
/** "12 March 2026", the name a day cell is read by. */
export const dayLabel = (date, monthNames = MONTH_NAMES) => { const [y, m, d] = date.split("-").map(Number); return `${d} ${monthNames[m - 1]} ${y}`; };
/** Short weekday names in the order of the week, starting at weekStart (0 Sunday, 1 Monday). */
export const weekdayOrder = (weekStart = 1, dayNames = DAY_NAMES) => Array.from({ length: 7 }, (_, i) => dayNames[(weekStart + i) % 7]);

/**
 * A year as week columns (Heatmap preset year): weeks is a list of 7-day columns starting on weekStart, with null
 * for days outside the year; months is [{ month (1-12), span }] for the header, one entry per month, spanning
 * the columns whose first day in the year falls in that month. start and end narrow it to part of the year.
 */
export function yearWeeks(year, weekStart = 1, start = null, end = null) {
  // start and end (ISO days) narrow the year to a part of it, e.g. one quarter on a phone.
  const first = start ?? iso(year, 1, 1), last = end ?? iso(year, 12, 31);
  let day = addDays(first, -((weekday(first) - weekStart + 7) % 7));
  const weeks = [];
  while (day <= last) {
    const week = [];
    for (let i = 0; i < 7; i++, day = addDays(day, 1)) week.push(day >= first && day <= last ? day : null);
    weeks.push(week);
  }
  const months = [];
  for (const week of weeks) {
    const month = Number(week.find(Boolean).slice(5, 7));
    if (months.at(-1)?.month === month) months.at(-1).span++; else months.push({ month, span: 1 });
  }
  return { weeks, months };
}

/** A month as week rows (Calendar): rows of 7, starting on weekStart, null outside the month. month is "YYYY-MM". */
export function monthWeeks(month, weekStart = 1) {
  const [y, m] = month.split("-").map(Number);
  const first = iso(y, m, 1), last = iso(y, m, daysIn(y, m));
  let day = addDays(first, -((weekday(first) - weekStart + 7) % 7));
  const rows = [];
  while (day <= last) {
    const row = [];
    for (let i = 0; i < 7; i++, day = addDays(day, 1)) row.push(day >= first && day <= last ? day : null);
    rows.push(row);
  }
  return rows;
}

/**
 * The day a key moves to from date, or null. layout "rows" (Calendar: a week per row) or "columns"
 * (Heatmap preset year: a week per column). Arrows move by a day and a week (sides swapped right to left), Home
 * and End to the start and end of the week, PageUp and PageDown by a month (with Shift by a year).
 */
export function dayFromKey(key, date, { layout = "rows", rtl = false, shift = false, weekStart = 1 } = {}) {
  const ahead = rtl ? "ArrowLeft" : "ArrowRight", behind = rtl ? "ArrowRight" : "ArrowLeft";
  const across = layout === "rows" ? 1 : 7, down = layout === "rows" ? 7 : 1;
  const intoWeek = (weekday(date) - weekStart + 7) % 7;
  switch (key) {
    case ahead: return addDays(date, across);
    case behind: return addDays(date, -across);
    case "ArrowDown": return addDays(date, down);
    case "ArrowUp": return addDays(date, -down);
    case "Home": return addDays(date, -intoWeek);
    case "End": return addDays(date, 6 - intoWeek);
    case "PageDown": return addMonths(date, shift ? 12 : 1);
    case "PageUp": return addMonths(date, shift ? -12 : -1);
    default: return null;
  }
}

/** For a keydown in a day grid: the day to move to, or null. Prevents scrolling when it moves. */
export function dayFromEvent(event, grid, layout) {
  if (isComposing(event) || event.altKey || event.ctrlKey || event.metaKey) return null;
  const from = event.target.closest?.("[data-date]")?.dataset.date;
  if (!from) return null;
  const rtl = getComputedStyle(grid).direction === "rtl";
  const to = dayFromKey(event.key, from, { layout, rtl, shift: event.shiftKey, weekStart: Number(grid.dataset.weekStart ?? 1) });
  if (!to) return null;
  event.preventDefault();
  return to;
}

/** Moves the roving tab stop to the cell of date (if it is in the grid) and focuses it. Returns the cell. */
export function focusDay(grid, date) {
  const cell = grid.querySelector(`[data-date="${date}"]`);
  if (!cell) return null;
  for (const c of grid.querySelectorAll("[data-date]")) c.tabIndex = c === cell ? 0 : -1;
  cell.focus();
  return cell;
}

/** Scrolls a horizontally scrolling grid so the cell of date is in view, without moving focus or the page. */
export function revealDay(scroller, date) {
  const cell = scroller.querySelector(`[data-date="${date}"]`);
  if (!cell || scroller.scrollWidth <= scroller.clientWidth) return;
  const box = scroller.getBoundingClientRect(), at = cell.getBoundingClientRect();
  scroller.scrollLeft += at.left - box.left - (box.width - at.width) / 2;
}

export const CALENDAR_TEXTS = { previous: "Previous month", next: "Next month", marked: "has entries" };

/** The date of today in UTC. Pass today from the app instead when the page is rendered on a server. */
export const todayIso = () => new Date().toISOString().slice(0, 10);

/** date kept within min and max (ISO days, either may be left out). */
export const clampDay = (date, min, max) => (min && date < min ? min : max && date > max ? max : date);

/**
 * The day a Calendar starts on (its Tab stop): the chosen day, else today if month (YYYY-MM) holds it, else
 * the first of month, else today; kept within min and max.
 */
export function startDay({ value, month, today, min, max } = {}) {
  const day = value || (month ? (today?.startsWith(month) ? today : `${month}-01`) : today || todayIso());
  return clampDay(day, min, max);
}

/**
 * What a Calendar shows for the month of active (the day with the Tab stop): its title ("March 2026"), the
 * months before and after (null when they lie wholly outside min and max) and the week rows of days, each
 * { date, day, label, selected, today, disabled, marked, stop } or null outside the month.
 */
export function calendarMonth({ active, value, today, min, max, marked = [], disabled = [], weekStart = 1, monthNames = MONTH_NAMES, markedLabel = CALENDAR_TEXTS.marked }) {
  const month = active.slice(0, 7);
  const [y, m] = month.split("-").map(Number);
  const before = addMonths(`${month}-01`, -1).slice(0, 7), after = addMonths(`${month}-01`, 1).slice(0, 7);
  const rows = monthWeeks(month, weekStart).map(row => row.map(date => {
    if (!date) return null;
    const isMarked = marked.includes(date);
    return {
      date, day: Number(date.slice(8)), label: isMarked ? `${dayLabel(date, monthNames)}, ${markedLabel}` : dayLabel(date, monthNames),
      selected: date === value, today: date === today, marked: isMarked, stop: date === active,
      disabled: disabled.includes(date) || Boolean(min && date < min) || Boolean(max && date > max),
    };
  }));
  return {
    month, title: `${monthNames[m - 1]} ${y}`, rows,
    previous: min && before < min.slice(0, 7) ? null : before,
    next: max && after > max.slice(0, 7) ? null : after,
  };
}
