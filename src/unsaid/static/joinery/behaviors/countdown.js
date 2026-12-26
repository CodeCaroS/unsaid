// The undo window. createCountdown(el, ms, onExpire) runs a timer that stops while the pointer is over el,
// while focus is inside it and while the page is hidden, and goes on with the time that was left. A message
// under the pointer or focus never disappears. A screen reader's reading cursor sends neither, so ms = 0 means
// no time limit at all: the box stays until it is dismissed (WCAG 2.2.1 Timing Adjustable).
// It also remembers where focus came from: returnFocus() sends it back there before the box goes, so a
// keyboard user who pressed Undo is not left at the page's start.
import { matchesShortcut } from "./shortcut.js";

export const UNDO_DURATION = 6000;

/** For aria-keyshortcuts: both, since the server can't know the platform. */
export const UNDO_KEYS = "Control+Z Meta+Z";

const open = [];
const field = target => !!target?.closest?.("textarea, input:not([type=checkbox], [type=radio], [type=button], [type=submit], [type=range]), [contenteditable]:not([contenteditable=false])");
const onKey = event => {
  if (event.defaultPrevented || event.repeat || event.shiftKey || field(event.target) || !matchesShortcut(event, "Mod+Z")) return;
  const last = open.findLast(entry => entry.el.isConnected);
  if (!last) return;
  event.preventDefault();
  last.run();
};
/**
 * While an undo toast is open, Ctrl+Z (Command+Z on Apple) undoes from anywhere on the page, so nobody has to
 * reach the button in time. Text fields keep their own undo, and an app that handled the key first wins. With
 * several open the latest undoes first. el is the toast: once it is gone from the page it no longer takes the key.
 * Returns a function that stops it.
 */
export function onUndoKey(el, run) {
  const entry = { el, run };
  if (!open.length) document.addEventListener("keydown", onKey);
  open.push(entry);
  return () => {
    const at = open.indexOf(entry);
    if (at >= 0) open.splice(at, 1);
    if (!open.length) document.removeEventListener("keydown", onKey);
  };
}

// Where focus came from, per toast or per stack: moving on inside a stack is not coming from the page.
const origins = new WeakMap();

export function createCountdown(el, ms = UNDO_DURATION, onExpire) {
  let left = ms, started = 0, timer = null, hovered = false, focused = false, done = false;
  const group = el.closest(".jn-toasts") ?? el;
  const run = () => {
    if (!(ms > 0) || done || timer || hovered || focused || document.hidden) return;
    started = performance.now();
    timer = setTimeout(() => { done = true; timer = null; onExpire?.(); }, left);
  };
  const pause = () => {
    if (!timer) return;
    clearTimeout(timer); timer = null;
    left = Math.max(0, left - (performance.now() - started));
  };
  const on = {
    pointerenter: () => { hovered = true; pause(); },
    pointerleave: () => { hovered = false; run(); },
    focusin: event => { if (!group.contains(event.relatedTarget)) origins.set(group, event.relatedTarget); focused = true; pause(); },
    focusout: event => { if (!el.contains(event.relatedTarget)) { focused = false; run(); } },
  };
  const visibility = () => (document.hidden ? pause() : run());
  for (const [type, fn] of Object.entries(on)) el.addEventListener(type, fn);
  document.addEventListener("visibilitychange", visibility);
  run();
  return {
    returnFocus() {
      const origin = origins.get(group);
      if (el.contains(document.activeElement) && origin?.isConnected) origin.focus();
    },
    stop() {
      done = true; clearTimeout(timer); timer = null;
      for (const [type, fn] of Object.entries(on)) el.removeEventListener(type, fn);
      document.removeEventListener("visibilitychange", visibility);
    },
  };
}
