// Menu: a list of actions on the native Popover API, with the keyboard of the APG menu button.
// createMenu(root, { onSelect }) takes a .jn-menu. Its list (.jn-menu__list[role=menu][popover]) opens from
// a button (.jn-menu__button with popovertarget) or, as a context menu, at the pointer on a right click or a
// long press in its area (.jn-menu__area). Focus goes to the first item when it opens (the last one after
// ArrowUp on the button); ArrowUp/ArrowDown move and wrap, Home/End jump, a letter moves to the next item
// that starts with it. Enter, Space or a click picks an item: the menu closes, focus goes back to where it
// was, and onSelect gets the item's data-value. Escape (the browser) and Tab close it. Items with
// aria-disabled="true" are skipped and never picked.
import { setVar } from "./css-var.js";
import { labelText } from "./label-text.js";

export const MENU_LONG_PRESS = 500;
const enabled = list => [...list.querySelectorAll('[role="menuitem"]')].filter(i => i.getAttribute("aria-disabled") !== "true");
const label = item => labelText(item.querySelector(".jn-menu__label") ?? item).trim().toLowerCase();

// Where the next item is: index i in a list of n, moved by key; -1 when the key does not move.
export function nextIndex(key, i, n) {
  if (!n) return -1;
  if (key === "ArrowDown") return (i + 1) % n;
  if (key === "ArrowUp") return (i - 1 + n) % n;
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  return -1;
}

// The next label after index i (wrapping) that starts with char; -1 when none does.
export function typeahead(labels, i, char) {
  const c = char.toLowerCase();
  for (let step = 1; step <= labels.length; step++) {
    const j = (i + step) % labels.length;
    if (labels[j].startsWith(c)) return j;
  }
  return -1;
}

export function createMenu(root, { onSelect = () => {}, longPress = MENU_LONG_PRESS } = {}) {
  const list = root.querySelector(".jn-menu__list");
  const button = root.querySelector(".jn-menu__button");
  const area = root.querySelector(".jn-menu__area");
  if (!list?.showPopover) return { destroy() {} };
  const listeners = [];
  const on = (el, type, fn, opts) => { if (!el) return; el.addEventListener(type, fn, opts); listeners.push([el, type, fn, opts]); };
  let focusLast = false, press = null, pressed = false;

  const focusAt = i => { const items = enabled(list); items[i]?.focus(); };
  const isOpen = () => list.matches(":popover-open");

  on(list, "toggle", event => {
    const open = event.newState === "open";
    button?.setAttribute("aria-expanded", String(open));
    if (open) { const items = enabled(list); (focusLast ? items.at(-1) : items[0])?.focus(); }
    else delete list.dataset.atPointer;
    focusLast = false;
  });

  on(button, "keydown", event => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    focusLast = event.key === "ArrowUp";
    if (isOpen()) focusAt(focusLast ? enabled(list).length - 1 : 0);
    else list.showPopover({ source: button });
  });

  on(list, "keydown", event => {
    const items = enabled(list);
    const i = items.indexOf(document.activeElement);
    if (event.key === "Tab") { list.hidePopover(); return; }
    let j = nextIndex(event.key, i, items.length);
    if (j < 0 && event.key.length === 1 && event.key !== " " && !event.ctrlKey && !event.metaKey && !event.altKey) {
      j = typeahead(items.map(label), i, event.key);
    }
    if (j < 0) return;
    event.preventDefault();
    items[j].focus();
  });

  on(list, "click", event => {
    const item = event.target.closest('[role="menuitem"]');
    if (!item || !list.contains(item)) return;
    if (item.getAttribute("aria-disabled") === "true") { event.preventDefault(); return; }
    list.hidePopover();
    onSelect(item.dataset.value);
  });

  // Context menu: opens where the pointer is, kept inside the window. The keyboard's context-menu key
  // (or Shift+F10) gives no pointer position, so it opens at the area's corner.
  // x is a pointer position from the left; CSS places the list from the inline start, which is the right
  // edge right to left, so x is turned into a distance from that edge first.
  const openAt = (clientX, y) => {
    if (isOpen()) list.hidePopover();
    const rtl = getComputedStyle(area).direction === "rtl";
    // The viewport without its scrollbar: the fixed list is placed against that, not against innerWidth.
    const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
    const x = rtl ? vw - clientX : clientX;
    list.dataset.atPointer = "";
    setVar(list, "--jn-menu-x", `${x}px`);
    setVar(list, "--jn-menu-y", `${y}px`);
    list.showPopover();
    const box = list.getBoundingClientRect();
    setVar(list, "--jn-menu-x", `${Math.max(0, Math.min(x, vw - box.width))}px`);
    setVar(list, "--jn-menu-y", `${Math.max(0, Math.min(y, vh - box.height))}px`);
  };
  on(area, "contextmenu", event => {
    event.preventDefault();
    if (pressed) return;
    if (press) { clearTimeout(press.timer); pressed = true; }
    const fromKey = event.button === -1 || (event.clientX === 0 && event.clientY === 0);
    const box = area.getBoundingClientRect();
    const start = getComputedStyle(area).direction === "rtl" ? box.right : box.left;
    openAt(fromKey ? start : event.clientX, fromKey ? box.top : event.clientY);
  });
  // The context-menu key and Shift+F10 on the focused area open it at its corner, also where the browser
  // sends no contextmenu event for them.
  on(area, "keydown", event => {
    if (event.target !== area || !(event.key === "ContextMenu" || (event.shiftKey && event.key === "F10"))) return;
    event.preventDefault();
    const box = area.getBoundingClientRect();
    openAt(getComputedStyle(area).direction === "rtl" ? box.right : box.left, box.top);
  });
  // The browser's own context menu never opens over this one (the context-menu key sends it on key up,
  // when focus is already in the list).
  on(list, "contextmenu", event => event.preventDefault());
  // iOS fires no contextmenu: a long press without moving opens it there too.
  on(area, "pointerdown", event => {
    if (event.pointerType !== "touch") return;
    clearTimeout(press?.timer);
    pressed = false;
    press = { x: event.clientX, y: event.clientY, timer: setTimeout(() => { pressed = true; openAt(press.x, press.y); }, longPress) };
  });
  on(area, "pointermove", event => {
    if (press && event.pointerType === "touch" && Math.hypot(event.clientX - press.x, event.clientY - press.y) > 10) { clearTimeout(press.timer); press = null; }
  });
  const release = event => {
    if (event.pointerType !== "touch") return;
    clearTimeout(press?.timer); press = null;
    setTimeout(() => { pressed = false; }, 0);
  };
  on(area, "pointerup", release);
  on(area, "pointercancel", release);
  // The tap that ends a long press does not also click what is under the finger.
  on(area, "click", event => { if (pressed) { event.preventDefault(); event.stopPropagation(); } }, { capture: true });

  return {
    destroy() {
      clearTimeout(press?.timer);
      for (const [el, type, fn, opts] of listeners) el.removeEventListener(type, fn, opts);
    },
  };
}
