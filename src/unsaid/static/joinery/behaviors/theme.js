// Instant theme switch: every transition is switched off for the frame in which the theme changes,
// so all colors change together instead of fading at different speeds. Turned back on two frames later.
// setTheme(root, { theme: "blue", scheme: "dark" }); an empty string or "plain"/"system" removes the attribute.
// The rule goes in a constructed stylesheet, not a <style> element: a strict Content-Security-Policy
// (style-src 'self') blocks the element and allows the sheet.
const OFF = "*, *::before, *::after { transition: none !important; }";
const DEFAULT = { theme: "plain", scheme: "" };

function pause(doc) {
  const Sheet = doc.defaultView?.CSSStyleSheet;
  if (!Sheet || !("adoptedStyleSheets" in doc)) return () => {}; // old browser: the colors may fade, nothing breaks
  const sheet = new Sheet();
  sheet.replaceSync(OFF);
  doc.adoptedStyleSheets = [...doc.adoptedStyleSheets, sheet];
  return () => { doc.adoptedStyleSheets = doc.adoptedStyleSheets.filter(s => s !== sheet); };
}

export function setTheme(root = document.documentElement, values = {}) {
  const doc = root.ownerDocument;
  for (const key of Object.keys(values)) {
    if (!(key in DEFAULT)) throw new Error(`setTheme: unknown key "${key}" (use theme or scheme)`);
  }
  const resume = pause(doc);
  for (const [key, value] of Object.entries(values)) {
    if (value && value !== DEFAULT[key] && value !== "system") root.dataset[key] = value;
    else delete root.dataset[key];
  }
  doc.defaultView.getComputedStyle(root).color; // apply the new colors while transitions are off
  return new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => { resume(); resolve(); })));
}
