// TreeView: the keyboard of the APG tree pattern, shared by React, Vue, Svelte and enhance.js (Jinja).
// The tree is one Tab stop (roving tabindex). ArrowDown and ArrowUp move through the visible items, Home
// and End jump to the first and last; ArrowRight opens a closed item, or moves into an open one; ArrowLeft
// closes an open item, or moves to its parent (both swapped in right to left). Enter and Space select;
// typing a letter moves to the next visible item starting with it.
import { isComposing } from "./keys.js";
import { labelText } from "./label-text.js";

const ITEM = '[role="treeitem"]';

/** The items a person can reach now: those not inside a closed (hidden) group. */
export function visibleItems(root) {
  return [...root.querySelectorAll(ITEM)].filter(i => !i.parentElement.closest('[role="group"][hidden]'));
}

const hasGroup = item => !!item.querySelector(':scope > [role="group"]');
const isOpen = item => item.getAttribute("aria-expanded") === "true";
const labelOf = item => labelText(item.querySelector(":scope > .jn-tree__label")).trim();

/**
 * For a keydown in a tree: what to do, or null. { focus: item } moves focus; { open: item } and
 * { close: item } show and hide an item's children; { select: item } chooses it. Prevents scrolling.
 */
export function treeAction(event, root) {
  if (isComposing(event) || event.altKey || event.ctrlKey || event.metaKey) return null;
  const item = event.target.closest?.(ITEM);
  if (!item || !root.contains(item)) return null;
  const items = visibleItems(root);
  const i = items.indexOf(item);
  const rtl = getComputedStyle(root).direction === "rtl";
  const into = rtl ? "ArrowLeft" : "ArrowRight", out = rtl ? "ArrowRight" : "ArrowLeft";
  let action = null;
  if (event.key === "ArrowDown" && i < items.length - 1) action = { focus: items[i + 1] };
  else if (event.key === "ArrowUp" && i > 0) action = { focus: items[i - 1] };
  else if (event.key === "Home") action = { focus: items[0] };
  else if (event.key === "End") action = { focus: items.at(-1) };
  else if (event.key === into && hasGroup(item)) action = isOpen(item) ? { focus: item.querySelector(`:scope > [role="group"] > ${ITEM}`) } : { open: item };
  else if (event.key === out) action = hasGroup(item) && isOpen(item) ? { close: item } : (item.parentElement.closest(ITEM) ? { focus: item.parentElement.closest(ITEM) } : null);
  else if (event.key === "Enter" || event.key === " ") action = { select: item };
  else if (event.key.length === 1 && /\S/.test(event.key)) {
    const k = event.key.toLocaleLowerCase();
    const next = [...items.slice(i + 1), ...items.slice(0, i)].find(x => labelOf(x).toLocaleLowerCase().startsWith(k));
    if (next) action = { focus: next };
  }
  if (event.key === into || event.key === out || event.key.startsWith("Arrow") || ["Home", "End", "Enter", " "].includes(event.key)) event.preventDefault();
  return action;
}

/** Applies open, close and select to a server-rendered tree (enhance.js); frameworks keep this in their state. */
export function applyTree(root, action) {
  if (action.open || action.close) {
    const item = action.open ?? action.close;
    item.setAttribute("aria-expanded", String(!!action.open));
    item.querySelector(':scope > [role="group"]').hidden = !action.open;
  }
  if (action.select) for (const i of root.querySelectorAll(ITEM)) i.setAttribute("aria-selected", String(i === action.select));
  if (action.focus) {
    for (const i of root.querySelectorAll(ITEM)) i.tabIndex = i === action.focus ? 0 : -1;
    action.focus.focus();
  }
}

/** Which item holds the tree's one Tab stop: the focused one, else the selected one, else the first; only items that are shown count. */
export function treeTabStop(items, expanded, focused, selected) {
  const shown = [];
  const walk = list => { for (const i of list ?? []) { shown.push(i.value); if (expanded.has(i.value)) walk(i.children); } };
  walk(items);
  if (shown.includes(focused)) return focused;
  if (shown.includes(selected)) return selected;
  return shown[0];
}

/** The values open at the start: items with expanded: true. */
export function initialExpanded(items) {
  const open = new Set();
  const walk = list => { for (const i of list ?? []) { if (i.expanded && i.children?.length) open.add(i.value); walk(i.children); } };
  walk(items);
  return open;
}
