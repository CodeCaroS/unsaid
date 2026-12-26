// Number field: − and + step the value by step, snapped to the step grid from min and kept within min and
// max. Typed input is left as typed; the browser checks it against min, max and step.

const decimals = n => (String(n).split(".")[1] ?? "").length;
const given = n => n !== undefined && n !== null && n !== "" && !Number.isNaN(Number(n));

/** The next value after a press: direction -1 or 1. An empty field starts at min, or 0 within the limits. */
export function stepValue(value, direction, { min, max, step = 1 } = {}) {
  const s = Number(step) > 0 ? Number(step) : 1;
  const lo = given(min) ? Number(min) : -Infinity, hi = given(max) ? Number(max) : Infinity;
  const base = given(min) ? Number(min) : 0;
  let next;
  if (!given(value)) next = Math.min(Math.max(base, lo), hi);
  else {
    const k = (Number(value) - base) / s;
    // Off the grid, the first press lands on the grid in that direction; on it, one step further.
    const snapped = direction > 0 ? Math.floor(k + 1e-9) + 1 : Math.ceil(k - 1e-9) - 1;
    next = base + snapped * s;
  }
  next = Math.min(Math.max(next, lo), hi);
  return Number(next.toFixed(Math.max(decimals(s), decimals(base))));
}

/** True when a press in this direction would not change the value, or the field is disabled or read-only (locked). */
export const atLimit = (value, direction, { min, max, locked = false } = {}) => Boolean(locked) ||
  (given(value) && (direction < 0 ? given(min) && Number(value) <= Number(min) : given(max) && Number(value) >= Number(max)));

/** What the status says after a press: "3 kg". The same text twice in a row gets a trailing no-break space,
    so the status changes and is said again. */
export function saidText(value, unit, previous = "") {
  const text = unit ? `${value} ${unit}` : String(value);
  return previous === text ? `${text}\u00a0` : text;
}

/** The phone keyboard: the decimal pad when only zero and up are allowed; none (the full keyboard, which has
    a minus) when the field takes negative numbers. */
export const numberInputMode = min => (given(min) && Number(min) >= 0 ? "decimal" : undefined);

/** The input's number, or null when it is empty or not a number. */
export const readNumber = input => (input.value === "" || Number.isNaN(input.valueAsNumber) ? null : input.valueAsNumber);

/** "Decrease {label}" -> "Decrease Weight". */
export const stepLabel = (template, label) => String(template).replaceAll("{label}", label);
