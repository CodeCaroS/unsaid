// Grammars for CodeBlock's syntax highlighting, as data: the JavaScript tokenizer (highlight.js) and the
// Python one (joinery.helpers.highlight_lines, from grammars.json written by npm run build) read the
// same rules, so every integration renders the same HTML.
//
// A grammar is a list of rules tried in order at the current position; the first that matches wins,
// and a character no rule matches is plain text. A rule is { t: type, p: pattern } or, for a match in
// parts, { g: [type per capture group], p: pattern }; a type "@lang" tokenizes that group with another
// grammar, "" is plain. Patterns use only what JavaScript and Python regular expressions share (ASCII
// classes, no lookbehind), and a grammar with i: true ignores case.
//
// Types: comment, keyword, string, literal (numbers, true/false/null), tag, attr (attribute and property
// names, object keys), variable, meta (PHP and template delimiters, decorators, doctype).

const words = list => `(?:${list.trim().split(/\s+/).join("|")})\\b`;
const NUMBER = String.raw`(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?n?)\b`;
const DQ = String.raw`"(?:[^"\\\n]|\\.)*"?`;
const SQ = String.raw`'(?:[^'\\\n]|\\.)*'?`;
const BLOCK = String.raw`/\*[\s\S]*?\*/|/\*[\s\S]*`;
const LINE = String.raw`//[^\n]*`;

const JS_KEYWORDS = `break case catch class const continue debugger default delete do else export extends finally for from
  function if import in instanceof let new of return static super switch this throw try typeof var void while with yield
  async await as get set`;
const TS_KEYWORDS = `${JS_KEYWORDS} interface type enum implements namespace declare readonly private protected public
  abstract keyof infer is satisfies unknown never any string number boolean symbol bigint object`;
const JS_LITERALS = "true false null undefined NaN Infinity";

const script = keywords => [
  { t: "comment", p: `${LINE}|${BLOCK}` },
  { t: "string", p: `${DQ}|${SQ}|\`(?:[^\`\\\\]|\\\\[\\s\\S])*\`?` },
  { t: "literal", p: NUMBER },
  { t: "keyword", p: words(keywords) },
  { t: "literal", p: words(JS_LITERALS) },
  { t: "meta", p: String.raw`@[A-Za-z_][\w.]*` },
  { t: "", p: String.raw`[A-Za-z_$][\w$]*` },
];
// JSX: tags and their attribute names; < followed by a letter or > starts a tag.
const jsx = keywords => [
  { t: "comment", p: `${LINE}|${BLOCK}` },
  { t: "", p: "=>|>=|>>>?" },
  { g: ["meta", "tag"], p: String.raw`(</?)([A-Za-z][\w.:-]*)` },
  { t: "meta", p: String.raw`/?>|</>|<>` },
  { g: ["attr", ""], p: String.raw`([A-Za-z_][\w:-]*)(=)(?=["'{])` },
  ...script(keywords),
];

const htmlLike = extra => [
  { t: "comment", p: String.raw`<!--[\s\S]*?-->|<!--[\s\S]*` },
  { t: "meta", p: String.raw`<![A-Za-z][^>]*>` },
  { g: ["meta", "tag", "", "@js", "meta", "tag", "meta"], p: String.raw`(<)(script)(\b[^>]*>)([\s\S]*?)(</)(script)(>)` },
  { g: ["meta", "tag", "", "@css", "meta", "tag", "meta"], p: String.raw`(<)(style)(\b[^>]*>)([\s\S]*?)(</)(style)(>)` },
  ...extra,
  { g: ["meta", "tag"], p: String.raw`(</?)([A-Za-z][\w:.-]*)` },
  { t: "meta", p: "/?>" },
  { g: ["attr", "", "string"], p: String.raw`([A-Za-z_:@#.\[\]()-][\w:.@\[\]()-]*)(=)("[^"]*"?|'[^']*'?|[^\s"'=<>\x60]+)` },
  { t: "literal", p: String.raw`&#?[A-Za-z0-9]+;` },
  { t: "", p: String.raw`[A-Za-z_][\w-]*` },
];

const PHP_KEYWORDS = `abstract and array as break callable case catch class clone const continue declare default do echo
  else elseif empty enddeclare endfor endforeach endif endswitch endwhile enum extends final finally fn for foreach function
  global goto if implements include include_once instanceof insteadof interface isset list match namespace new or print
  private protected public readonly require require_once return static switch throw trait try unset use var while xor
  yield int float string bool void mixed never iterable object self parent`;
const PY_KEYWORDS = `and as assert async await break class continue def del elif else except finally for from global if
  import in is lambda nonlocal not or pass raise return try while with yield match case`;
const JINJA_EXPR = [
  { t: "string", p: `${DQ}|${SQ}` },
  { t: "literal", p: NUMBER },
  { t: "keyword", p: words(`if else elif endif for endfor in macro endmacro call endcall set endset from import with
    endwith block endblock extends include filter endfilter not and or is raw endraw`) },
  { t: "literal", p: words("true false none True False None") },
  { t: "", p: String.raw`[A-Za-z_]\w*` },
];

export const GRAMMARS = {
  js: script(JS_KEYWORDS),
  ts: script(TS_KEYWORDS),
  jsx: jsx(JS_KEYWORDS),
  tsx: jsx(TS_KEYWORDS),
  html: htmlLike([]),
  vue: htmlLike([{ g: ["meta", "@js", "meta"], p: String.raw`(\{\{)([\s\S]*?)(\}\})` }]),
  svelte: htmlLike([{ g: ["meta", "@js", "meta"], p: String.raw`(\{[#:/@]?)([^{}]*)(\})` }]),
  jinja: htmlLike([
    { t: "comment", p: String.raw`\{#[\s\S]*?#\}` },
    { g: ["meta", "@jinja-expr", "meta"], p: String.raw`(\{%-?)([\s\S]*?)(-?%\})` },
    { g: ["meta", "@jinja-expr", "meta"], p: String.raw`(\{\{-?)([\s\S]*?)(-?\}\})` },
  ]),
  "jinja-expr": JINJA_EXPR,
  css: [
    { t: "comment", p: BLOCK },
    { t: "string", p: `${DQ}|${SQ}` },
    { t: "keyword", p: String.raw`@[\w-]+|!important\b` },
    { t: "attr", p: String.raw`-{0,2}[A-Za-z_][\w-]*(?=\s*:[^;{}]*[;}])` },
    { t: "variable", p: String.raw`--[\w-]+` },
    { t: "literal", p: String.raw`#[0-9a-fA-F]{3,8}\b` },
    { t: "tag", p: String.raw`[.#][A-Za-z_-][\w-]*` },
    { t: "literal", p: String.raw`-?(?:\d+\.?\d*|\.\d+)(?:[A-Za-z]+|%)?` },
    { t: "", p: String.raw`[A-Za-z_][\w-]*` },
  ],
  json: [
    { g: ["attr", ""], p: String.raw`("(?:[^"\\\n]|\\.)*")(\s*:)` },
    { t: "string", p: DQ },
    { t: "literal", p: String.raw`-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|(?:true|false|null)\b` },
  ],
  php: [
    { t: "meta", p: String.raw`<\?php\b|<\?=|\?>|#\[[^\]\n]*\]` },
    { t: "comment", p: `${LINE}|#[^\\n]*|${BLOCK}` },
    { t: "variable", p: String.raw`\$[A-Za-z_]\w*` },
    { t: "string", p: `${DQ}|${SQ}` },
    { t: "literal", p: NUMBER },
    { t: "literal", p: words("true false null TRUE FALSE NULL") },
    { t: "keyword", p: words(PHP_KEYWORDS) },
    { t: "", p: String.raw`[A-Za-z_]\w*` },
  ],
  python: [
    { t: "comment", p: String.raw`#[^\n]*` },
    { t: "string", p: String.raw`[rbfuRBFU]{0,2}(?:"""[\s\S]*?"""|"""[\s\S]*|'''[\s\S]*?'''|'''[\s\S]*)` },
    { t: "string", p: `[rbfuRBFU]{0,2}(?:${DQ}|${SQ})` },
    { t: "meta", p: String.raw`@[A-Za-z_][\w.]*` },
    { t: "literal", p: NUMBER },
    { t: "keyword", p: words(PY_KEYWORDS) },
    { t: "literal", p: words("True False None") },
    { t: "", p: String.raw`[A-Za-z_]\w*` },
  ],
  bash: [
    { t: "comment", p: String.raw`#[^\n]*` },
    { t: "string", p: String.raw`"(?:[^"\\]|\\[\s\S])*"?|'[^']*'?` },
    { t: "variable", p: String.raw`\$\{[^}\n]*\}|\$[A-Za-z_]\w*|\$[0-9#?@*$!-]` },
    { t: "keyword", p: words("if then else elif fi for while until do done case esac in function return export local select") },
    { t: "attr", p: String.raw`--?[A-Za-z][\w-]*` },
    { t: "", p: String.raw`[A-Za-z_][\w./-]*` },
  ],
  sql: { i: true, rules: [
    { t: "comment", p: String.raw`--[^\n]*|/\*[\s\S]*?\*/|/\*[\s\S]*` },
    { t: "string", p: String.raw`'(?:[^']|'')*'?` },
    { t: "literal", p: String.raw`\d+(?:\.\d+)?\b|(?:true|false|null)\b` },
    { t: "keyword", p: words(`select from where and or not in is like between join inner left right outer full cross on as group
      by order having limit offset insert into values update set delete create table view index drop alter add primary key
      foreign references unique distinct union all exists case when then else end with returning asc desc`) },
    { t: "", p: String.raw`[A-Za-z_]\w*` },
  ] },
  yaml: [
    { t: "comment", p: String.raw`#[^\n]*` },
    { t: "meta", p: String.raw`---|\.\.\.` },
    { g: ["attr", ""], p: String.raw`([A-Za-z_][\w .-]*?)(:)(?=\s)` },
    { t: "string", p: `${DQ}|${SQ}` },
    { t: "variable", p: String.raw`[&*][\w-]+` },
    { t: "literal", p: String.raw`-?\d+(?:\.\d+)?\b|(?:true|false|null|yes|no|on|off)\b|~` },
    { t: "", p: String.raw`[A-Za-z_][\w-]*` },
  ],
};

/** Names people use for the same language. */
export const ALIASES = {
  javascript: "js", mjs: "js", cjs: "js", typescript: "ts", react: "jsx", py: "python", sh: "bash", shell: "bash",
  zsh: "bash", console: "bash", xml: "html", svg: "html", htm: "html", jinja2: "jinja", j2: "jinja", yml: "yaml",
  scss: "css",
};
