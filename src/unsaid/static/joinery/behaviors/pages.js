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
