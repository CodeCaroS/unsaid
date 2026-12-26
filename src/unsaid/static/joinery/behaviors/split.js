// SplitPanels: a separator between two panes that people move with the pointer or the keyboard (the
// WAI-ARIA window splitter: role=separator, focusable, aria-valuenow between aria-valuemin and aria-valuemax,
// and aria-valuetext "40%", so screen readers say the share itself rather than a percentage of the range). ArrowLeft and
// ArrowRight move it by step (swapped in right to left), Home and End to min and max. Enter shrinks the
// first pane to min, and Enter again puts it back where it was; a click on the separator without dragging
// does the same. Its two arrows (.jn-split__step) move it by step with a tap or click, so a single pointer reaches
// what the arrow keys reach without dragging (WCAG 2.5.7). The share of the first pane is the CSS variable --jn-split, set through the CSSOM.
import { setVar } from "./css-var.js";
import { isComposing } from "./keys.js";

const clamp = (v, min, max) => Math.min(Math.max(Math.round(v), min), max);

/** The value a key moves the separator to, or null when the key does not move it. restore is where Enter goes back to from min. */
export function splitFromKey(key, value, { min = 20, max = 80, step = 5, restore = 50, rtl = false } = {}) {
  const more = rtl ? "ArrowLeft" : "ArrowRight", less = rtl ? "ArrowRight" : "ArrowLeft";
  if (key === more) return clamp(value + step, min, max);
  if (key === less) return clamp(value - step, min, max);
  if (key === "Home") return min;
  if (key === "End") return max;
  if (key === "Enter") return value > min ? min : clamp(restore > min ? restore : 50, min, max);
  return null;
}

/** Wires a .jn-split: keyboard and pointer on its separator. Returns { set(value), destroy() }. */
export function createSplit(root, { onChange } = {}) {
  const sep = root.querySelector(":scope > .jn-split__separator");
  if (!sep) return { set() {}, destroy() {} };
  const num = (name, fallback) => (sep.hasAttribute(name) ? Number(sep.getAttribute(name)) : fallback);
  const range = () => ({ min: num("aria-valuemin", 20), max: num("aria-valuemax", 80), step: Number(root.dataset.step ?? 5) });
  let restore = num("aria-valuenow", 50);
  const rtl = () => getComputedStyle(root).direction === "rtl";
  const show = v => {
    const { min, max } = range();
    if (v <= min) sep.dataset.at = "min"; else if (v >= max) sep.dataset.at = "max"; else delete sep.dataset.at;
    sep.setAttribute("aria-valuenow", String(v)); sep.setAttribute("aria-valuetext", `${v}%`); setVar(root, "--jn-split", `${v}%`);
  };
  const now = () => num("aria-valuenow", 50);
  const move = v => { if (v === now()) return; show(v); onChange?.(v); };
  // Enter and a plain click: to min and back. Leaving a position other than min remembers it.
  const collapse = () => { const v = now(); if (v > range().min) restore = v; move(splitFromKey("Enter", v, { ...range(), restore })); };
  show(restore);
  const onKey = event => {
    if (isComposing(event) || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Enter") { event.preventDefault(); collapse(); return; }
    const v = splitFromKey(event.key, now(), { ...range(), rtl: rtl() });
    if (v === null) return;
    event.preventDefault();
    move(v);
  };
  let pressed = false, dragged = false, arrow = null, startX = 0, grab = 0;
  const fromPointer = event => {
    // A press is rarely perfectly still, a finger less than a mouse: up to here it is a tap.
    if (!dragged && Math.abs(event.clientX - startX) < (event.pointerType === "touch" ? 10 : 4)) return;
    dragged = true;
    const box = root.getBoundingClientRect();
    const share = ((event.clientX - grab - box.left) / box.width) * 100;
    const { min, max } = range();
    move(clamp(rtl() ? 100 - share : share, min, max));
  };
  const down = event => {
    if (event.button !== 0) return;
    pressed = true;
    dragged = false;
    arrow = event.target.closest?.(".jn-split__step") ?? null;
    startX = event.clientX;
    // The line follows from where it was taken, not from its edge.
    const at = sep.getBoundingClientRect();
    grab = startX - (rtl() ? at.right : at.left);
    try { sep.setPointerCapture(event.pointerId); } catch { /* a pointer the browser no longer tracks */ }
    sep.addEventListener("pointermove", fromPointer);
    event.preventDefault();
    sep.focus();
  };
  const stop = () => { pressed = false; sep.removeEventListener("pointermove", fromPointer); };
  // Only a press that began on the separator with the main button counts as a click.
  const up = event => {
    const click = pressed && !dragged && event.button === 0;
    stop();
    if (!click) return;
    if (!arrow) { collapse(); return; }
    const r = arrow.getBoundingClientRect();
    if (event.clientY < r.top || event.clientY > r.bottom) return; // slid off the arrow: nothing happens
    const { min, max, step } = range();
    move(clamp(now() + Number(arrow.dataset.step) * step, min, max));
  };
  sep.addEventListener("keydown", onKey);
  sep.addEventListener("pointerdown", down);
  sep.addEventListener("pointerup", up);
  sep.addEventListener("pointercancel", stop);
  sep.addEventListener("lostpointercapture", stop);
  return {
    set: v => { const c = clamp(v, range().min, range().max); if (c > range().min) restore = c; show(c); },
    destroy() {
      for (const [t, f] of [["keydown", onKey], ["pointerdown", down], ["pointerup", up], ["pointercancel", stop], ["lostpointercapture", stop], ["pointermove", fromPointer]]) sep.removeEventListener(t, f);
    },
  };
}
