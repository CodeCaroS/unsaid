// Sets a custom property through the CSSOM. A strict Content Security Policy (style-src without
// 'unsafe-inline') blocks style="" attributes in the HTML, but not element.style set from script, so
// components set their variables here after mounting instead of rendering a style attribute.
export function setVar(el, name, value) {
  if (!el) return;
  if (value === undefined || value === null) el.style.removeProperty(name);
  else el.style.setProperty(name, value);
}
