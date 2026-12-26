// Themes from one accent color. createTheme({ name, accent }) derives every color token for light and
// dark in OKLCH, where equal lightness steps look equal across hues, then checks each pair joinery
// promises (CONTRAST_PAIRS) and darkens or lightens the foreground until it passes. themeCss(theme)
// writes the CSS block, so an app can add a theme without building joinery.
// Used by scripts/theme.mjs (npm run theme) and tests/contrast.test.js.

// [foreground, background, minimum ratio, why] — WCAG 1.4.3 text (4.5) and 1.4.11 non-text (3).
export const CONTRAST_PAIRS = [
  ["ink", "paper", 4.5, "body text"],
  ["ink", "soft", 4.5, "text on recessed surfaces"],
  ["quiet", "paper", 4.5, "secondary text"],
  ["quiet", "soft", 4.5, "secondary text on recessed surfaces"],
  ["marker-text", "marker", 4.5, "text on the marker"],
  ["on-accent", "accent", 4.5, "pressed segment, filled controls"],
  ["paper", "ink", 4.5, "primary button label"],
  ["error", "paper", 4.5, "error text and danger button"],
  ["ink", "raised", 4.5, "text on dialogs and sheets"],
  ["quiet", "raised", 4.5, "secondary text on dialogs and sheets"],
  ["error", "raised", 4.5, "error text in dialogs"],
  ["ok", "paper", 4.5, "success text"],
  ["error", "soft", 4.5, "error text on recessed surfaces, pressed danger button"],
  ["ok", "soft", 4.5, "success text on recessed surfaces"],
  ["ok", "raised", 4.5, "success text in dialogs"],
  ["accent", "raised", 3, "switch, checkbox and progress fill in dialogs (non-text)"],
  ["accent", "paper", 3, "running status, progress fill, rail marker (non-text)"],
  ["quiet", "paper", 3, "text field border (non-text)"],
  ["code-keyword", "soft", 4.5, "keywords and tags in a CodeBlock"],
  ["code-string", "soft", 4.5, "strings in a CodeBlock"],
  ["code-literal", "soft", 4.5, "numbers, names and values in a CodeBlock"],
  ["code-keyword", "paper", 4.5, "highlighted code on the page"],
  ["code-string", "paper", 4.5, "highlighted code on the page"],
  ["code-literal", "paper", 4.5, "highlighted code on the page"],
];
export const COLOR_NAMES = ["paper", "ink", "quiet", "line", "edge", "soft", "raised", "marker", "marker-text", "marker-edge", "accent", "on-accent", "error", "ok", "code-keyword", "code-string", "code-literal"];
// Code colors are optional in a theme file: what is missing is derived (codeColors) and checked like the rest.
export const CODE_COLOR_NAMES = ["code-keyword", "code-string", "code-literal"];
export const NAME_PATTERN = /^[a-z][a-z0-9-]{0,30}$/;

// sRGB hex <-> OKLCH (Björn Ottosson's OKLab, https://bottosson.github.io/posts/oklab/).
const toLinear = c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const toGamma = c => (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055);
export function hexToOklch(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) throw new Error(`not a #rrggbb color: ${hex}`);
  const [r, g, b] = [0, 2, 4].map(i => toLinear(parseInt(m[1].slice(i, i + 2), 16) / 255));
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const mm = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  const L = 0.2104542553 * l + 0.793617785 * mm - 0.0040720468 * s;
  const A = 1.9779984951 * l - 2.428592205 * mm + 0.4505937099 * s;
  const B = 0.0259040371 * l + 0.7827717662 * mm - 0.808675766 * s;
  return { l: L, c: Math.hypot(A, B), h: ((Math.atan2(B, A) * 180) / Math.PI + 360) % 360 };
}
const oklchToLinear = ({ l, c, h }) => {
  const a = c * Math.cos((h * Math.PI) / 180), b = c * Math.sin((h * Math.PI) / 180);
  const L = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const M = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const S = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S, -1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S,
    -0.0041960863 * L - 0.7034186147 * M + 1.707614701 * S];
};
const inGamut = rgb => rgb.every(v => v >= -1e-4 && v <= 1 + 1e-4);
/** OKLCH to #rrggbb; chroma is reduced until the color fits sRGB, so the hue and lightness stay. */
export function oklchToHex({ l, c, h }) {
  let lo = 0, hi = c, rgb = oklchToLinear({ l, c, h });
  if (!inGamut(rgb)) {
    for (let i = 0; i < 24; i++) { const mid = (lo + hi) / 2; inGamut(oklchToLinear({ l, c: mid, h })) ? (lo = mid) : (hi = mid); }
    rgb = oklchToLinear({ l, c: lo, h });
  }
  return `#${rgb.map(v => Math.round(Math.min(1, Math.max(0, toGamma(Math.min(1, Math.max(0, v))))) * 255).toString(16).padStart(2, "0")).join("")}`;
}

const luminance = hex => {
  const [r, g, b] = [1, 3, 5].map(i => toLinear(parseInt(hex.slice(i, i + 2), 16) / 255));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
/** WCAG contrast ratio of two #rrggbb colors (alpha ignored). */
export function contrast(a, b) {
  const [x, y] = [luminance(a.slice(0, 7)), luminance(b.slice(0, 7))].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

/** Every pair of CONTRAST_PAIRS that fails, for one scheme's colors ({ paper: "#fff", ... }). */
export function contrastFailures(colors) {
  return CONTRAST_PAIRS.filter(([fg, bg, min]) => colors[fg] !== "transparent" && contrast(colors[fg], colors[bg]) < min)
    .map(([fg, bg, min, why]) => ({ fg, bg, min, why, ratio: Math.round(contrast(colors[fg], colors[bg]) * 100) / 100 }));
}

// Moves a color's lightness away from bg in small steps until it reaches min against bg.
function push(hex, bg, min) {
  const c = hexToOklch(hex);
  const dir = luminance(bg) > 0.18 ? -1 : 1;
  for (let i = 0; i < 100 && contrast(hex, bg) < min; i++) { c.l = Math.min(1, Math.max(0, c.l + dir * 0.01)); hex = oklchToHex(c); }
  return hex;
}

// Three hues far apart (blue-violet, green, amber-brown), dark enough on light ground and light enough on
// dark ground, then moved until they reach 4.5:1 on soft and paper.
const CODE_HUES = { "code-keyword": 275, "code-string": 155, "code-literal": 50 };
function codeColors(colors, dark) {
  const out = {};
  for (const [k, h] of Object.entries(CODE_HUES)) {
    let hex = colors[k] ?? oklchToHex(dark ? { l: 0.8, c: 0.11, h } : { l: 0.46, c: 0.14, h });
    for (let i = 0; i < 3; i++) for (const bg of ["soft", "paper"]) hex = push(hex, colors[bg], 4.5);
    out[k] = hex;
  }
  return out;
}

/** A theme from a file, with the code colors it leaves out derived from its own paper and soft. */
export function withCodeColors(theme) {
  const colors = { ...theme.colors };
  const [light, dark] = [0, 1].map(i => codeColors(Object.fromEntries(Object.entries(colors).map(([k, v]) => [k, v[i]])), i === 1));
  for (const k of CODE_COLOR_NAMES) colors[k] ??= [light[k], dark[k]];
  return { ...theme, colors };
}

function scheme(accent, dark, overrides) {
  const { c, h } = accent;
  const n = (l, chroma = 0.008) => oklchToHex({ l, c: Math.min(chroma, c), h });
  const colors = dark ? {
    paper: n(0.18, 0.006), ink: n(0.94, 0.01), quiet: n(0.74), line: n(0.32), soft: n(0.22, 0.005), raised: n(0.3, 0.005),
    accent: oklchToHex({ l: 0.76, c: Math.min(c, 0.16), h }), error: oklchToHex({ l: 0.78, c: 0.13, h: 25 }), ok: oklchToHex({ l: 0.8, c: 0.13, h: 150 }),
  } : {
    paper: "#ffffff", ink: n(0.24, 0.03), quiet: n(0.5, 0.025), line: n(0.91), soft: n(0.97, 0.004), raised: "#ffffff",
    accent: oklchToHex({ l: 0.5, c: Math.min(c, 0.17), h }), error: oklchToHex({ l: 0.5, c: 0.18, h: 27 }), ok: oklchToHex({ l: 0.47, c: 0.11, h: 150 }),
  };
  colors.marker = oklchToHex({ l: 0.9, c: Math.min(c, 0.13), h });
  colors["marker-text"] = n(0.24, 0.03);
  colors["marker-edge"] = "transparent";
  colors["on-accent"] = dark ? colors.paper : "#ffffff";
  colors.edge = `${colors.ink}1f`;
  Object.assign(colors, codeColors(colors, dark), overrides);
  // Fix what fails: foregrounds move away from their background.
  for (let round = 0; round < 3; round++) {
    for (const [fg, bg, min] of CONTRAST_PAIRS) {
      if (colors[fg] === "transparent" || contrast(colors[fg], colors[bg]) >= min || fg === "paper") continue;
      colors[fg] = push(colors[fg], colors[bg], min);
    }
    colors.edge = `${colors.ink}1f`;
  }
  return colors;
}

/**
 * Corners a theme may choose (#83): one set for the whole theme, so every control, surface and mark keeps the
 * same relation (s, m and l keep their order). slight is the default tokens.json carries; the round circles
 * and thin lines stay round in every set. The focus ring follows the corners by itself (outline follows border-radius).
 */
export const CORNERS = {
  sharp: { s: "0px", m: "0px", l: "0px" },
  slight: { s: "3px", m: "6px", l: "8px" },
  round: { s: "6px", m: "12px", l: "16px" },
};

/**
 * A full theme from one accent: { name, label, description, font, corners, colors: { token: [light, dark] } }.
 * marker: an own highlighter color (default: a light tint of the accent). font: a font stack. corners: a key
 * of CORNERS (default: the tokens' own, slight).
 */
export function createTheme({ name, label = name, accent, marker, font, corners, description = "" }) {
  if (!NAME_PATTERN.test(name ?? "")) throw new Error(`theme name must be lowercase letters, digits and dashes: ${name}`);
  if (corners !== undefined && !CORNERS[corners]) throw new Error(`corners must be one of ${Object.keys(CORNERS).join(", ")}`);
  const base = hexToOklch(accent);
  const extra = marker ? { marker } : {};
  const light = scheme(base, false, extra), dark = scheme(base, true, extra);
  const colors = Object.fromEntries(COLOR_NAMES.map(k => [k, [light[k], dark[k]]]));
  return { name, label, description, ...(font ? { font } : {}), ...(corners ? { corners } : {}), colors };
}

/** tokens.json shadow.raised, kept in step by tests/contrast.test.js: the geometry and black at 18 %. */
export const SHADOW_RAISED = "0 16px 48px 0 #0000002e";
const splitShadow = s => { const at = s.lastIndexOf(" "); return [s.slice(0, at), s.slice(at + 1)]; };
/** The shadow's color with the ink's hue and the shadow's own alpha; black when the ink is no plain hex color. */
export function tintShadowColor(color, ink) {
  const alpha = /^#[0-9a-f]{8}$/i.test(color) ? color.slice(7) : "ff";
  return /^#[0-9a-f]{6}([0-9a-f]{2})?$/i.test(ink ?? "") ? `${ink.slice(0, 7)}${alpha}` : color;
}
/** A one-layer shadow ("x y blur spread #color") tinted with the ink, as the light scheme of a theme uses it. */
export const tintShadow = (shadow, ink) => { const [geometry, color] = splitShadow(shadow); return `${geometry} ${tintShadowColor(color, ink)}`; };

/** The CSS for one theme: a [data-theme] block with light-dark() pairs, the shadow in its ink, and the font and corners if it has them. */
export function themeCss(theme, { selector = `:root[data-theme="${theme.name}"]`, prefix = "jn" } = {}) {
  if (!NAME_PATTERN.test(theme.name)) throw new Error(`bad theme name: ${theme.name}`);
  const safe = v => { if (!/^(#[0-9a-f]{6}([0-9a-f]{2})?|transparent)$/i.test(v)) throw new Error(`not a color: ${v}`); return v; };
  const lines = COLOR_NAMES.map(k => `  --${prefix}-color-${k}: light-dark(${safe(theme.colors[k][0])}, ${safe(theme.colors[k][1])});`);
  // The raised shadow takes the theme's light ink, at the strength of the black one, so it belongs to the
  // theme's colors; dark mode keeps black, where a light ink would glow instead of shade.
  const [geometry, black] = splitShadow(SHADOW_RAISED);
  lines.push(`  --${prefix}-shadow-raised: ${geometry} light-dark(${tintShadowColor(black, theme.colors.ink[0])}, ${black});`);
  if (theme.font) {
    if (/[;{}<>\\]/.test(theme.font)) throw new Error("font stack must not contain ; { } < > or \\");
    lines.push(`  --${prefix}-font-sans: ${theme.font};`);
  }
  if (theme.corners) {
    const set = CORNERS[theme.corners];
    if (!set) throw new Error(`corners must be one of ${Object.keys(CORNERS).join(", ")}`);
    for (const k of ["s", "m", "l"]) lines.push(`  --${prefix}-radius-${k}: ${set[k]};`);
  }
  return `${selector} {\n${lines.join("\n")}\n}\n`;
}
