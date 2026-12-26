// Keyboard shortcuts written once, shown and matched per platform.
// "Mod" is Command on Apple platforms and Ctrl elsewhere, so no shortcut hard-codes either.
//   formatShortcut("Mod+Shift+K")      -> "⌘⇧K" on a Mac, "Ctrl+Shift+K" elsewhere (for a visible <kbd>)
//   ariaKeyShortcuts("Mod+K")          -> "Meta+K" / "Control+K" (for aria-keyshortcuts)
//   matchesShortcut(event, "Mod+K")    -> true when the keydown event is that shortcut
// A shortcut without a modifier (a single character, with or without Shift) never fires while the user types in a field,
// and should be switchable off by the app (WCAG 2.1.4).
const MODIFIERS = ["Mod", "Ctrl", "Alt", "Shift"];
const MAC_SIGNS = { Mod: "⌘", Ctrl: "⌃", Alt: "⌥", Shift: "⇧", Enter: "↩\uFE0E", Escape: "Esc" };
const OTHER_NAMES = { Mod: "Ctrl", Escape: "Esc" };

export const isApple = (nav = globalThis.navigator) =>
  /Mac|iPhone|iPad|iPod/.test(nav?.userAgentData?.platform ?? nav?.platform ?? nav?.userAgent ?? "");

export function parseShortcut(shortcut) {
  const parts = shortcut.split("+").map(p => p.trim()).filter(Boolean);
  const key = parts.pop();
  if (!key || MODIFIERS.includes(key)) throw new Error(`shortcut "${shortcut}" needs a key after its modifiers`);
  for (const m of parts) if (!MODIFIERS.includes(m)) throw new Error(`shortcut "${shortcut}": unknown modifier "${m}" (use ${MODIFIERS.join(", ")})`);
  return { modifiers: MODIFIERS.filter(m => parts.includes(m)), key };
}

export function formatShortcut(shortcut, { apple = isApple() } = {}) {
  const { modifiers, key } = parseShortcut(shortcut);
  const name = k => (apple ? MAC_SIGNS[k] : OTHER_NAMES[k]) ?? (k.length === 1 ? k.toUpperCase() : k);
  return apple ? [...modifiers, key].map(name).join("") : [...modifiers, key].map(name).join("+");
}

/** The keys one by one, as Kbd draws them as keycaps: ["⌘", "K"] on a Mac, ["Ctrl", "Shift", "K"] elsewhere. */
export function shortcutKeys(shortcut, { apple = isApple() } = {}) {
  const { modifiers, key } = parseShortcut(shortcut);
  return [...modifiers, key].map(k => (apple ? MAC_SIGNS[k] : OTHER_NAMES[k]) ?? (k.length === 1 ? k.toUpperCase() : k));
}

export function ariaKeyShortcuts(shortcut, { apple = isApple() } = {}) {
  const { modifiers, key } = parseShortcut(shortcut);
  const aria = { Mod: apple ? "Meta" : "Control", Ctrl: "Control", Alt: "Alt", Shift: "Shift" };
  return [...modifiers.map(m => aria[m]), key.length === 1 ? key.toUpperCase() : key].join("+");
}

// What a screen reader should say for a shortcut, in words: the signs ⌘ ⌥ ⇧ are read badly or not at all.
//   speakShortcut("Mod+Shift+K") -> "Command Shift K" on a Mac, "Control Shift K" elsewhere
const SPOKEN = { apple: { Mod: "Command", Ctrl: "Control", Alt: "Option", Shift: "Shift", Enter: "Return" }, other: { Mod: "Control", Ctrl: "Control", Alt: "Alt", Shift: "Shift" } };

export function speakShortcut(shortcut, { apple = isApple() } = {}) {
  const { modifiers, key } = parseShortcut(shortcut);
  const words = SPOKEN[apple ? "apple" : "other"];
  return [...modifiers, key].map(k => words[k] ?? (k.length === 1 ? k.toUpperCase() : k)).join(" ");
}

const typing = target => !!target?.closest?.("input, textarea, select, [contenteditable]:not([contenteditable=false])");

export function matchesShortcut(event, shortcut, { apple = isApple() } = {}) {
  const { modifiers, key } = parseShortcut(shortcut);
  // Shift only picks the character ("K", "?"): such a shortcut is still a character someone may be typing.
  if (key.length === 1 && modifiers.every(m => m === "Shift") && typing(event.target)) return false;
  const want = {
    meta: apple && modifiers.includes("Mod"),
    ctrl: (!apple && modifiers.includes("Mod")) || modifiers.includes("Ctrl"),
    alt: modifiers.includes("Alt"),
    shift: modifiers.includes("Shift"),
  };
  if (event.metaKey !== want.meta || event.ctrlKey !== want.ctrl || event.altKey !== want.alt) return false;
  // Shift changes the character of printable keys ("?" is Shift+/), so it is only compared when asked for or for named keys.
  if (want.shift && !event.shiftKey) return false;
  if (!want.shift && event.shiftKey && key.length > 1) return false;
  return event.key.toLowerCase() === key.toLowerCase();
}
