// Avatar: initials from a name, the fallback when a picture is missing or fails to load.
// helpers.initials in packages/python is the same function, so Jinja renders the same HTML.

/** "Ada Lovelace" -> "AL", "Grace" -> "G", "  " -> "". First letter of the first and the last word. */
export function initials(name) {
  const words = String(name ?? "").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "";
  const first = Array.from(words[0])[0];
  const last = words.length > 1 ? Array.from(words.at(-1))[0] : "";
  return (first + last).toUpperCase();
}

/** "{n} more" with n filled in. */
export const moreText = (text, n) => String(text).replaceAll("{n}", String(n));

/** True when an <img> has finished loading without a picture (missing file, blocked, broken). */
export const imageFailed = img => Boolean(img?.complete && img.naturalWidth === 0 && img.getAttribute("src"));
