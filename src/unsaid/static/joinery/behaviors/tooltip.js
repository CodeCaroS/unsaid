// Tooltip timing and wiring. createTooltip(root) takes a .jn-tooltip wrapper: its first other child is the
// trigger, which gets aria-describedby (and aria-keyshortcuts if the bubble carries data-keyshortcuts).
// The first tooltip waits `delay` ms on hover; once one has been open, the next opens at once and without
// animation (data-instant) for `skip` ms, so moving along a toolbar is fast. Keyboard focus shows it at once,
// Escape hides it. Touch has no hover: a long press (TOOLTIP_LONG_PRESS ms, without moving) shows it, the
// tap that ends that press does not activate the trigger, and it hides TOOLTIP_TOUCH_HIDE ms after the
// finger lifts or at the next touch elsewhere. The pointer may move onto the bubble without it going
// (WCAG 1.4.13 Hoverable): leaving hides it only after TOOLTIP_LEAVE ms, and coming back cancels that.
// Never put essential information here.
export const TOOLTIP_DELAY = 700;
export const TOOLTIP_SKIP = 300;
export const TOOLTIP_LONG_PRESS = 500;
export const TOOLTIP_TOUCH_HIDE = 1500;
export const TOOLTIP_LEAVE = 150;
let open = null;
let lastHidden = -Infinity;

export function createTooltip(root, { delay = TOOLTIP_DELAY, skip = TOOLTIP_SKIP, longPress = TOOLTIP_LONG_PRESS, touchHide = TOOLTIP_TOUCH_HIDE } = {}) {
  const bubble = root.querySelector(":scope > .jn-tooltip__bubble");
  const trigger = [...root.children].find(c => c !== bubble);
  if (!bubble || !trigger) return { show() {}, hide() {}, destroy() {} };
  const ids = new Set((trigger.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean));
  ids.add(bubble.id);
  trigger.setAttribute("aria-describedby", [...ids].join(" "));
  if (bubble.dataset.keyshortcuts) trigger.setAttribute("aria-keyshortcuts", bubble.dataset.keyshortcuts);
  let timer, press = null, pressed = false;

  const api = {
    show(instant = false) {
      clearTimeout(timer);
      if (open && open !== api) open.hide();
      root.toggleAttribute("data-instant", instant);
      root.setAttribute("data-open", "");
      open = api;
    },
    hide() {
      clearTimeout(timer);
      if (!root.hasAttribute("data-open")) return;
      root.removeAttribute("data-open");
      if (open === api) open = null;
      lastHidden = performance.now();
    },
    destroy() { api.hide(); clearTimeout(press?.timer); for (const [type, fn, on, opts] of listeners) on.removeEventListener(type, fn, opts); },
  };
  const hover = event => {
    if (event.pointerType === "touch") return;
    if (root.hasAttribute("data-open")) { clearTimeout(timer); return; } // back from the gap or the bubble
    if (open || performance.now() - lastHidden < skip) api.show(true);
    else { clearTimeout(timer); timer = setTimeout(() => api.show(false), delay); }
  };
  // Touch: a long press without moving shows the tooltip.
  const touchDown = event => {
    if (event.pointerType !== "touch") return;
    clearTimeout(timer); clearTimeout(press?.timer);
    pressed = false;
    press = { x: event.clientX, y: event.clientY, timer: setTimeout(() => { pressed = true; api.show(true); }, longPress) };
  };
  const touchMove = event => {
    if (press && event.pointerType === "touch" && Math.hypot(event.clientX - press.x, event.clientY - press.y) > 10) { clearTimeout(press.timer); press = null; }
  };
  const touchUp = event => {
    if (event.pointerType !== "touch" || !press) return;
    clearTimeout(press.timer); press = null;
    if (pressed) timer = setTimeout(() => api.hide(), touchHide);
  };
  const elsewhere = event => { if (event.pointerType === "touch" && !root.contains(event.target)) api.hide(); };
  // The tap that ends a long press only showed the tooltip; it does not also press the button.
  const swallowClick = event => { if (pressed) { pressed = false; event.preventDefault(); event.stopPropagation(); } };
  const noMenu = event => { if (press || pressed) event.preventDefault(); };
  const listeners = [
    ["pointerdown", touchDown, root],
    ["pointermove", touchMove, root],
    ["pointerup", touchUp, root],
    ["pointercancel", touchUp, root],
    ["click", swallowClick, root, true],
    ["contextmenu", noMenu, root],
    ["pointerdown", elsewhere, root.ownerDocument],
    ["pointerenter", hover, root],
    ["pointerleave", event => {
      if (event.pointerType === "touch") return;
      clearTimeout(timer);
      if (root.hasAttribute("data-open")) timer = setTimeout(() => api.hide(), TOOLTIP_LEAVE); else api.hide();
    }, root],
    ["focusin", () => { if (trigger.matches(":focus-visible")) api.show(open !== null); }, root],
    ["focusout", () => api.hide(), root],
    ["keydown", event => { if (event.key === "Escape" && root.hasAttribute("data-open")) api.hide(); }, root.ownerDocument],
  ];
  for (const [type, fn, on, opts] of listeners) on.addEventListener(type, fn, opts);
  return api;
}
