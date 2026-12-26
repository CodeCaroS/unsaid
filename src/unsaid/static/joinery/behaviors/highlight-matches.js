// Marks every match of a search in a container with the CSS Custom Highlight API: no <mark> elements are
// added, so the DOM, the text that screen readers read and what the framework renders stay untouched.
// The container gets the class jn-marked; mark.css paints the highlight "jn-match" in the marker colors.
//   const done = highlightMatches(list, "pasta");   // -> { count, clear() }
// Where the API is missing (CSS.highlights undefined) nothing is painted and supported is false: wrap the
// matches in Mark components instead. Matching ignores case; the query is plain text, not a pattern.
const NAME = "jn-match";

export const highlightSupported = () => typeof CSS !== "undefined" && "highlights" in CSS && typeof Highlight === "function";

// A case-insensitive pattern finds the matches in the text as it is: lowercasing the text first can change
// its length ("İ" becomes two characters) and move every offset after it.
const pattern = query => new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "giu");

// With fold, accents are ignored too ("zurich" finds "Zürich"), as Combobox and Autocomplete filter: each
// character is folded on its own and remembers where it came from, so the offsets stay in the real text.
const foldChar = c => c.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
export function foldedMatches(text, needle) {
  // start[k] and end[k]: the source character that the folded string's position k came from.
  const start = [], end = [];
  let folded = "";
  for (let i = 0; i < text.length; ) {
    const c = String.fromCodePoint(text.codePointAt(i));
    for (const f of foldChar(c)) { folded += f; for (let k = 0; k < f.length; k++) { start.push(i); end.push(i + c.length); } }
    i += c.length;
  }
  const q = [...needle].map(foldChar).join(""), out = [];
  if (!q) return out;
  for (let at = folded.indexOf(q); at >= 0; at = folded.indexOf(q, at + q.length)) {
    let to = end[at + q.length - 1];
    // A combining mark right after the match belongs to its last letter (a decomposed "u" + "¨").
    while (to < text.length && /\p{M}/u.test(text[to])) to++;
    out.push([start[at], to]);
  }
  return out;
}

export function findRanges(root, query, { fold = false } = {}) {
  const needle = query?.trim();
  if (!needle) return [];
  const ranges = [];
  const walker = root.ownerDocument.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const found = fold ? foldedMatches(node.data, needle) : [...node.data.matchAll(pattern(needle))].map(m => [m.index, m.index + m[0].length]);
    for (const [start, end] of found) {
      const range = root.ownerDocument.createRange();
      range.setStart(node, start);
      range.setEnd(node, end);
      ranges.push(range);
    }
  }
  return ranges;
}

// The latest search per container: an older handle's clear() leaves a newer search alone.
const current = new WeakMap();

export function highlightMatches(root, query, { name = NAME, fold = false } = {}) {
  const ranges = findRanges(root, query, { fold });
  if (!highlightSupported()) return { count: ranges.length, supported: false, clear() {} };
  const own = CSS.highlights.get(name) ?? new Highlight();
  // Ranges of other containers stay; this container's earlier matches go.
  for (const r of [...own]) if (root.contains(r.startContainer)) own.delete(r);
  for (const r of ranges) own.add(r);
  CSS.highlights.set(name, own);
  root.classList.add("jn-marked");
  const handle = {
    count: ranges.length,
    supported: true,
    clear() {
      for (const r of ranges) own.delete(r);
      if (current.get(root) === handle) { current.delete(root); root.classList.remove("jn-marked"); }
    },
  };
  current.set(root, handle);
  return handle;
}
