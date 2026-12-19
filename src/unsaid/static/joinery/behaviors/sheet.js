// Swipe-to-dismiss for a bottom sheet. createSheetDrag(sheet, handle, { onDismiss }) lets the handle (the bar
// with the grabber and title) drag the sheet down. Pulled up past its top it gives way less and less (rubber
// banding); let go, it closes when pulled down far enough or flicked down fast, and springs back otherwise.
// Dragging is an extra: the close button and Escape do the same for everyone who can't or doesn't swipe.
export const SHEET_DISTANCE = 0.25; // share of the sheet's height
export const SHEET_VELOCITY = 0.5;  // px per ms, downwards

/** Damped overscroll: x pixels pulled, d the size, c how elastic (0.55 is the value Kivy names for iOS). */
export const rubberBand = (x, d, c = 0.55) => (1 - 1 / ((x * c) / d + 1)) * d;

export function createSheetDrag(sheet, handle, { onDismiss, distance = SHEET_DISTANCE, velocity = SHEET_VELOCITY } = {}) {
  let start = null, samples = [];
  const offset = event => event.clientY - start;
  const set = dy => { sheet.style.translate = dy ? `0 ${dy}px` : ""; };

  const down = event => {
    if (event.button > 0 || event.target.closest("button, a, input, textarea, select")) return;
    start = event.clientY; samples = [{ y: event.clientY, t: event.timeStamp }];
    try { handle.setPointerCapture?.(event.pointerId); } catch { /* pointer already gone */ }
    sheet.setAttribute("data-dragging", "");
  };
  const move = event => {
    if (start === null) return;
    const dy = offset(event);
    samples.push({ y: event.clientY, t: event.timeStamp });
    samples = samples.filter(s => event.timeStamp - s.t < 100);
    set(dy >= 0 ? dy : -rubberBand(-dy, sheet.offsetHeight || 1));
  };
  const up = event => {
    if (start === null) return;
    const dy = offset(event);
    const first = samples[0];
    const speed = first && event.timeStamp > first.t ? (event.clientY - first.y) / (event.timeStamp - first.t) : 0;
    start = null;
    sheet.removeAttribute("data-dragging");
    set(0);
    if (dy > (sheet.offsetHeight || 1) * distance || speed > velocity) onDismiss?.();
  };
  const cancel = () => { start = null; sheet.removeAttribute("data-dragging"); set(0); };

  const listeners = [["pointerdown", down], ["pointermove", move], ["pointerup", up], ["pointercancel", cancel]];
  for (const [type, fn] of listeners) handle.addEventListener(type, fn);
  return { destroy() { for (const [type, fn] of listeners) handle.removeEventListener(type, fn); } };
}
