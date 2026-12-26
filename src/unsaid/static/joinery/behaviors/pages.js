// Which page numbers to show: the first, the last, and `around` pages on each side of the current one,
// with "gap" where pages are left out. pageWindow(5, 10) -> [1, "gap", 4, 5, 6, "gap", 10].
// A gap of a single page shows that page instead, since "…" would take the same room.
export function pageWindow(page, count, around = 1) {
  if (count < 1) return [];
  const p = Math.min(Math.max(1, page), count);
  const keep = new Set([1, count]);
  for (let i = p - around; i <= p + around; i++) if (i >= 1 && i <= count) keep.add(i);
  const sorted = [...keep].sort((a, b) => a - b), out = [];
  for (const n of sorted) {
    const prev = out.at(-1);
    if (typeof prev === "number" && n - prev === 2) out.push(prev + 1);
    else if (typeof prev === "number" && n - prev > 2) out.push("gap");
    out.push(n);
  }
  return out;
}

/** Fills {name} placeholders: fill("Showing {shown} of {total}", { shown: 20, total: 134 }). */
export const fill = (text, values) => text.replace(/\{(\w+)\}/g, (m, k) => (k in values ? String(values[k]) : m));

// When the last batch came, the Show more button goes away, and with it the focus of whoever pressed it.
// keepFocusIn(root, target) watches for that: if the focused element inside root disappears, focus goes
// to target(where) (the status line, made focusable from script) instead of the page's start. `where` is
// root, or the element that took root's place when a server page swapped root out whole (htmx outerHTML).
// Returns a stop function.
export function keepFocusIn(root, target) {
  if (!root || typeof MutationObserver === "undefined") return () => {};
  const doc = root.ownerDocument;
  let inside = null, spot = null;
  const track = event => {
    inside = event.target;
    const parent = root.parentElement;
    spot = parent && { parent, index: [...parent.children].indexOf(root) };
  };
  root.addEventListener("focusin", track);
  const observer = new MutationObserver(() => {
    if (!inside || inside.isConnected) return;
    inside = null;
    const active = doc.activeElement;
    if (active && active !== doc.body) return;
    const swapped = spot?.parent.isConnected ? spot.parent.children[spot.index] : null;
    const where = root.isConnected ? root : swapped?.classList.contains(root.classList[0]) ? swapped : null;
    const to = where && target(where);
    if (to) { to.tabIndex = -1; to.focus(); }
  });
  observer.observe(doc.body, { childList: true, subtree: true });
  return () => { observer.disconnect(); root.removeEventListener("focusin", track); };
}
