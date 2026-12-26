// Syntax highlighting for CodeBlock: code in, lines of tokens out. The grammars are data
// (highlight-grammars.js); joinery.helpers.highlight_lines in Python runs the same loop over the same
// rules, so React, Vue, Svelte and Jinja render the same HTML. The output is text and token types only:
// renderers wrap a typed token in <span class="jn-code__<type>">, so nothing is ever parsed as HTML.
import { GRAMMARS, ALIASES } from "./highlight-grammars.js";

export const TOKEN_TYPES = ["comment", "keyword", "string", "literal", "tag", "attr", "variable", "meta"];

const compiled = new Map();
function grammar(name) {
  if (!compiled.has(name)) {
    const g = GRAMMARS[name];
    const rules = Array.isArray(g) ? g : g.rules, flags = Array.isArray(g) || !g.i ? "y" : "yi";
    compiled.set(name, rules.map(r => ({ re: new RegExp(r.p, flags), types: r.g ?? null, type: r.t ?? "" })));
  }
  return compiled.get(name);
}

/** The grammar name for a language name or alias, or null if there is none. */
export function languageName(language) {
  const key = String(language ?? "").toLowerCase();
  const name = ALIASES[key] ?? key;
  return Object.hasOwn(GRAMMARS, name) ? name : null;
}

function tokenize(code, name, out) {
  const rules = grammar(name);
  let pos = 0, plain = "";
  const push = (t, s) => {
    if (!s) return;
    if (!t) { plain += s; return; }
    if (plain) { out.push({ t: "", s: plain }); plain = ""; }
    out.push({ t, s });
  };
  outer: while (pos < code.length) {
    for (const rule of rules) {
      rule.re.lastIndex = pos;
      const m = rule.re.exec(code);
      if (!m || m[0].length === 0) continue;
      if (rule.types) {
        rule.types.forEach((t, i) => {
          const part = m[i + 1];
          if (!part) return;
          if (t.startsWith("@")) { if (plain) { out.push({ t: "", s: plain }); plain = ""; } tokenize(part, t.slice(1), out); }
          else push(t, part);
        });
      } else push(rule.type, m[0]);
      pos += m[0].length;
      continue outer;
    }
    plain += code[pos++];
  }
  if (plain) out.push({ t: "", s: plain });
  return out;
}

/**
 * Lines of tokens: [[{ t: type or "", s: text }]]. Without a known language every line is one plain
 * token. Neighbouring tokens of the same type are merged; a token that spans lines is split at each line.
 */
export function highlightLines(code, language) {
  const text = String(code ?? "");
  const name = languageName(language);
  const tokens = name ? tokenize(text, name, []) : [{ t: "", s: text }];
  const lines = [[]];
  for (const { t, s } of tokens) {
    s.split("\n").forEach((part, i) => {
      if (i) lines.push([]);
      if (!part) return;
      const line = lines[lines.length - 1], last = line[line.length - 1];
      if (last && last.t === t) last.s += part; else line.push({ t, s: part });
    });
  }
  return lines;
}
