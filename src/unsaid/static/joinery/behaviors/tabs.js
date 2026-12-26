// Tabs: the keyboard of the APG tabs pattern, shared by React, Vue, Svelte and enhance.js (Jinja).
// ArrowRight/ArrowLeft move to the next or previous tab and wrap (swapped in right-to-left), Home and End
// jump to the first and last. With automatic activation the focused tab is also selected; with manual
// activation Enter or Space (the native button click) selects it. Only the selected tab is in the Tab
// order (roving tabindex), so Tab goes from the tab list straight to the panel.
import { isComposing } from "./keys.js";

/** Index of the tab a key moves to from index i of n tabs, or -1 when the key does not move. */
export function nextTab(key, i, n, rtl = false) {
  if (!n) return -1;
  const forward = rtl ? "ArrowLeft" : "ArrowRight", back = rtl ? "ArrowRight" : "ArrowLeft";
  if (key === forward) return (i + 1) % n;
  if (key === back) return (i - 1 + n) % n;
  if (key === "Home") return 0;
  if (key === "End") return n - 1;
  return -1;
}

/** For a keydown on a tab list: the tab to move to, or null. Prevents the page from scrolling when it moves. */
export function tabFromKey(event, list) {
  if (isComposing(event) || event.altKey || event.ctrlKey || event.metaKey) return null;
  const tabs = [...list.querySelectorAll('[role="tab"]')];
  const i = tabs.indexOf(event.target.closest?.('[role="tab"]'));
  if (i < 0) return null;
  const rtl = getComputedStyle(list).direction === "rtl";
  const j = nextTab(event.key, i, tabs.length, rtl);
  if (j < 0) return null;
  event.preventDefault();
  return tabs[j];
}

/** Shows the tab with data-value = value in a server-rendered .jn-tabs: selection, tabindex and panels. */
export function showTab(root, value) {
  for (const tab of root.querySelectorAll('.jn-tabs__list [role="tab"]')) {
    const on = tab.dataset.value === value;
    tab.setAttribute("aria-selected", String(on));
    tab.tabIndex = on ? 0 : -1;
    const panel = root.ownerDocument.getElementById(tab.getAttribute("aria-controls"));
    if (panel) panel.hidden = !on;
  }
}
