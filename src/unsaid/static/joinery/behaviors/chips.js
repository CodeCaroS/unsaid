// Filter chips and active filters. Values keep the order of the options, so the app gets the same
// array for the same choice, whatever order the chips were pressed in.
export const CHIP_TEXTS = { more: "Show {n} more", less: "Show fewer", remove: "Remove {label}", clear: "Clear filters", active: "Active filters" };
export const fill = (text, values) => text.replace(/\{(\w+)\}/g, (m, key) => (key in values ? String(values[key]) : m));

export function toggleValue(options, values = [], value) {
  const chosen = new Set(values);
  chosen.has(value) ? chosen.delete(value) : chosen.add(value);
  return options.map(o => o.value).filter(v => chosen.has(v));
}

// Which options are folded away: past the first `visible`, unless expanded or chosen (a chosen chip
// never hides). `keep` is the chip just pressed: un-pressing it doesn't fold it away under the focus;
// it folds at the next Show more / Show fewer. Returns how many are hidden and a test per index.
export function folded(options, values = [], visible = Infinity, expanded = false, keep) {
  const chosen = new Set(values);
  if (keep !== undefined && keep !== null) chosen.add(keep);
  const hidden = options.map((o, i) => !expanded && i >= visible && !chosen.has(o.value));
  return { hidden, count: hidden.filter(Boolean).length, foldable: options.length > visible };
}

// After a chip is removed, focus goes to the remove button now at the same place, else the one before,
// else the Clear button, so keyboard users don't land on the page's start.
export function refocusAfterRemove(root, index) {
  if (!root?.isConnected) return;
  const buttons = [...root.querySelectorAll(".jn-chip__remove")];
  (buttons[index] ?? buttons[index - 1] ?? root.querySelector(".jn-active-filters__clear"))?.focus();
}

// When the last filter goes (removed, or Clear) the group goes with the focused button. If focus fell
// to the page's start, it goes to the element with the id emptyFocus (the search field or the results
// heading, say). Call it when the list has just become empty.
export function focusWhenEmpty(emptyFocus) {
  const active = document.activeElement;
  if (emptyFocus && (!active || active === document.body)) document.getElementById(emptyFocus)?.focus();
}

// A sticky bar tells the page its height, so focused fields scroll into view below it (WCAG 2.4.11).
export function watchStickyHeight(el, name = "--jn-filterbar-height") {
  if (!el || typeof ResizeObserver === "undefined") return () => {};
  const root = el.ownerDocument.documentElement;
  const observer = new ResizeObserver(() => root.style.setProperty(name, `${Math.ceil(el.getBoundingClientRect().height)}px`));
  observer.observe(el);
  return () => { observer.disconnect(); root.style.removeProperty(name); };
}
