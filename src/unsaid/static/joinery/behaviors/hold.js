// Hold-to-confirm as a small state machine, shared by the React, Vue and Svelte HoldButton.
// States: "idle" -> "holding" -> "done". Holding is never the only way (WCAG 2.1.1, no timing per keystroke):
// a press that was not held to the end, and the plain click a screen reader, voice or switch control sends,
// goes to "asking", where the button says "Confirm:" and a second press does it. Leaving the button or Escape
// goes back to "idle". There is no time limit on the answer; a press within `gap` ms of the one before is
// ignored, so a double click or a tremor never confirms.
// Frameworks only wire events: pointerdown start(), pointerup or leaving cancel(), click press(), keydown start(),
// keyup keyUp(), blur and Escape leave().
import { labelText } from "./label-text.js";

/**
 * @param {{ duration?: number, onConfirm?: () => void, onChange?: (state: "idle"|"holding"|"asking"|"done") => void,
 *           resetAfter?: number, gap?: number }} options
 */
export function createHold({ duration = 1200, onConfirm, onChange, resetAfter = 1500, gap = 500 } = {}) {
  let state = "idle";
  let timer = null;
  let keyed = false;   // a hold key went down on this button and is not up yet
  let spent = false;   // this press already confirmed by holding: the click or keyup that ends it does nothing
  let askedAt = 0;
  const set = next => { if (next !== state) { state = next; onChange?.(state); } };
  const clear = () => { if (timer !== null) { clearTimeout(timer); timer = null; } };

  const confirm = () => {
    timer = null;
    set("done");
    onConfirm?.();
    if (resetAfter > 0) timer = setTimeout(() => { timer = null; set("idle"); }, resetAfter);
  };
  const cancel = () => {
    // The click that ends a full hold follows at once; if none comes (slid off first), the next press counts again.
    if (spent) setTimeout(() => { spent = false; }, 100);
    if (state !== "holding") return;
    clear();
    set("idle");
  };
  const press = () => {
    if (spent) { spent = false; return; }
    cancel();
    if (state === "idle") { askedAt = performance.now(); set("asking"); }
    else if (state === "asking") {
      const now = performance.now();
      if (now - askedAt >= gap) confirm(); else askedAt = now;
    }
  };

  return {
    get state() { return state; },
    start({ key = false } = {}) {
      keyed = key;
      spent = false;
      if (state !== "idle") return;
      set("holding");
      timer = setTimeout(() => { spent = true; confirm(); }, duration);
    },
    cancel,
    press,
    keyUp() { if (keyed) { keyed = false; press(); } },
    /** Takes a hold or the question back. True if there was one, so Escape then does nothing else. */
    leave() {
      const open = state === "holding" || state === "asking";
      keyed = spent = false;
      cancel();
      if (state === "asking") set("idle");
      return open;
    },
    destroy() { clear(); },
  };
}

/** What a screen reader should hear when the state changes: the question, then that it was confirmed. */
export function holdSpeech(el, state, confirmedLabel = "Confirmed:") {
  if (state !== "asking" && state !== "done") return "";
  const ask = el.querySelector(".jn-hold__ask")?.textContent ?? "", label = labelText(el.querySelector(".jn-button__label"));
  return (state === "asking" ? label : `${confirmedLabel} ${label.slice(ask.length)}`).trim();
}

/** Keys that hold the button from the keyboard. Auto-repeat must be ignored by the caller (event.repeat). */
export const HOLD_KEYS = [" ", "Enter"];

// Sliding off the button cancels. A mouse that leaves sends pointerleave; a finger doesn't (touch is
// captured by the element it started on), so pointermove checks whether the point is still on it.
// Never capture the pointer: that would keep a hold going after the user slid away to abort.
export function pointerOutside(el, event) {
  const r = el.getBoundingClientRect();
  return event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom;
}
