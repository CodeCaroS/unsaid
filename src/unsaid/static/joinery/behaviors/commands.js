// Command menu search. filterCommands(commands, query, recent) returns the commands to show, best first.
// A command is { id, label, keywords?, shortcut? }. With an empty query the recent ones come first (in the
// order given), then the rest in their own order. With a query, matches rank: label starts with it, a word
// starts with it, contains it, then letters in order (fuzzy). Commands that don't match are left out.
const rankOf = (text, q) => {
  if (text.startsWith(q)) return 0;
  if (text.split(/[\s\-_/]+/).some(word => word.startsWith(q))) return 1;
  if (text.includes(q)) return 2;
  let at = 0, gaps = 0;
  for (const ch of q) {
    const found = text.indexOf(ch, at);
    if (found < 0) return Infinity;
    gaps += found - at; at = found + 1;
  }
  return 3 + gaps / 100;
};

export function filterCommands(commands, query = "", recent = []) {
  const q = query.trim().toLowerCase();
  const indexed = commands.map((command, index) => ({ command, index }));
  if (!q) {
    const r = id => { const i = recent.indexOf(id); return i < 0 ? Infinity : i; };
    return indexed.sort((a, b) => r(a.command.id) - r(b.command.id) || a.index - b.index).map(x => x.command);
  }
  return indexed
    .map(x => ({ ...x, rank: Math.min(rankOf(x.command.label.toLowerCase(), q),
      ...(x.command.keywords ?? []).map(k => rankOf(k.toLowerCase(), q) + 0.5)) }))
    .filter(x => x.rank < Infinity)
    .sort((a, b) => a.rank - b.rank || a.index - b.index)
    .map(x => x.command);
}

/** Moves the active option by delta, wrapping at both ends. -1 when the list is empty. */
export const moveActive = (index, delta, length) => (length ? (index + delta + length) % length : -1);
