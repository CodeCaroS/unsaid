// Hold-to-confirm as a small state machine, shared by the React, Vue and Svelte HoldButton.
// States: "idle" -> "holding" -> "done". Releasing before the time is up goes back to "idle".
// Frameworks only wire pointer and key events to start() and cancel() and render the state.

/**
 * @param {{ duration?: number, onConfirm?: () => void, onChange?: (state: "idle"|"holding"|"done") => void,
 *           resetAfter?: number }} options
 */
export function createHold({ duration = 1200, onConfirm, onChange, resetAfter = 1500 } = {}) {
  let state = "idle";
  let timer = null;
  const set = next => { if (next !== state) { state = next; onChange?.(state); } };
  const clear = () => { if (timer !== null) { clearTimeout(timer); timer = null; } };

  return {
    get state() { return state; },
    start() {
      if (state !== "idle") return;
      set("holding");
      timer = setTimeout(() => {
        timer = null;
        set("done");
        onConfirm?.();
        if (resetAfter > 0) timer = setTimeout(() => { timer = null; set("idle"); }, resetAfter);
      }, duration);
    },
    cancel() {
      if (state !== "holding") return;
      clear();
      set("idle");
    },
    destroy() { clear(); },
  };
}

/** Keys that hold the button from the keyboard. Auto-repeat must be ignored by the caller (event.repeat). */
export const HOLD_KEYS = [" ", "Enter"];
