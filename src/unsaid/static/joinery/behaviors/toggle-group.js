// ToggleGroup: a toolbar of toggle buttons (APG toolbar pattern), shared by React, Vue, Svelte and
// enhance.js (Jinja). The group is one Tab stop; ArrowRight/ArrowLeft move between the buttons and wrap
// (swapped in right-to-left), Home and End jump to the ends. Space or Enter (the native click) presses a
// button; every button is on or off on its own (aria-pressed).
import { nextTab } from "./tabs.js";
import { isComposing } from "./keys.js";

const ITEM = ".jn-toggle-group__item";

/** For a keydown in a toggle group: the button to move to, or null. Prevents the page from scrolling when it moves. */
export function toggleItemFromKey(event, group) {
  if (isComposing(event) || event.altKey || event.ctrlKey || event.metaKey) return null;
  const items = [...group.querySelectorAll(ITEM)];
  const i = items.indexOf(event.target.closest?.(ITEM));
  if (i < 0) return null;
  const j = nextTab(event.key, i, items.length, getComputedStyle(group).direction === "rtl");
  if (j < 0) return null;
  event.preventDefault();
  return items[j];
}

/** The values pressed after toggling one, in the order of the buttons. */
export function toggleValue(value, item, order) {
  const on = new Set(value ?? []);
  if (on.has(item)) on.delete(item); else on.add(item);
  return order.filter(v => on.has(v));
}

/** Which button holds the group's one Tab stop: the one last focused, else the first. */
export const tabStop = (items, focused) => (items.some(i => !i.separator && i.value === focused) ? focused : items.find(i => !i.separator)?.value);

/** Moves the Tab stop to one button of a server-rendered group. */
export function moveTabStop(group, target) {
  for (const item of group.querySelectorAll(ITEM)) item.tabIndex = item === target ? 0 : -1;
}
