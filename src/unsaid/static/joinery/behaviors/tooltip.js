// Tooltip timing and wiring. createTooltip(root) takes a .jn-tooltip wrapper: its first other child is the
// trigger, which gets aria-describedby (and aria-keyshortcuts if the bubble carries data-keyshortcuts).
// The first tooltip waits `delay` ms on hover; once one has been open, the next opens at once and without
// animation (data-instant) for `skip` ms, so moving along a toolbar is fast. Keyboard focus shows it at once,
// Escape hides it. Touch has no hover, so touch pointers are ignored: never put essential information here.
export const TOOLTIP_DELAY = 700;
export const TOOLTIP_SKIP = 300;
let open = null;
let lastHidden = -Infinity;

export function createTooltip(root, { delay = TOOLTIP_DELAY, skip = TOOLTIP_SKIP } = {}) {
  const bubble = root.querySelector(":scope > .jn-tooltip__bubble");
  const trigger = [...root.children].find(c => c !== bubble);
  if (!bubble || !trigger) return { show() {}, hide() {}, destroy() {} };
  const ids = new Set((trigger.getAttribute("aria-describedby") ?? "").split(/\s+/).filter(Boolean));
  ids.add(bubble.id);
  trigger.setAttribute("aria-describedby", [...ids].join(" "));
  if (bubble.dataset.keyshortcuts) trigger.setAttribute("aria-keyshortcuts", bubble.dataset.keyshortcuts);
  let timer;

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
    destroy() { api.hide(); for (const [type, fn, on] of listeners) on.removeEventListener(type, fn); },
  };
  const hover = event => {
    if (event.pointerType === "touch") return;
    if (open || performance.now() - lastHidden < skip) api.show(true);
    else { clearTimeout(timer); timer = setTimeout(() => api.show(false), delay); }
  };
  const listeners = [
    ["pointerenter", hover, root],
    ["pointerleave", () => api.hide(), root],
    ["focusin", () => { if (trigger.matches(":focus-visible")) api.show(open !== null); }, root],
    ["focusout", () => api.hide(), root],
    ["keydown", event => { if (event.key === "Escape" && root.hasAttribute("data-open")) api.hide(); }, root.ownerDocument],
  ];
  for (const [type, fn, on] of listeners) on.addEventListener(type, fn);
  return api;
}
