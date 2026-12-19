// Remembers the color mode (light, dark, system) and the theme a person picked, in localStorage.
// Values are checked on read: a stored value that isn't one of the known ones is ignored, so a
// tampered or outdated entry can never set an arbitrary attribute.
import { setTheme } from "./theme.js";
import { THEMES } from "./themes.js";

export const SCHEMES = ["light", "dark", "system"];
export const STORAGE_KEY = "joinery-theme";
// The built-in themes (generated from tokens/themes/); pass your own list to offer fewer or custom ones.
export const DEFAULT_THEMES = THEMES;

const storageOf = storage => {
  if (storage !== undefined) return storage;
  try { return globalThis.localStorage ?? null; } catch { return null; } // blocked storage throws on access
};

/** The stored choice, or the first theme and "system". themes: the allowed theme values. */
export function readTheme({ key = STORAGE_KEY, themes = DEFAULT_THEMES.map(t => t.value), storage } = {}) {
  let saved = null;
  try { saved = JSON.parse(storageOf(storage)?.getItem(key) ?? "null"); } catch { saved = null; }
  return {
    theme: themes.includes(saved?.theme) ? saved.theme : themes[0],
    scheme: SCHEMES.includes(saved?.scheme) ? saved.scheme : "system",
  };
}

/** Stores the choice. Private mode or a full quota only means it isn't remembered. */
export function saveTheme({ theme, scheme }, { key = STORAGE_KEY, storage } = {}) {
  try { storageOf(storage)?.setItem(key, JSON.stringify({ theme, scheme })); } catch { /* not remembered */ }
}

/** Applies a choice to the page in one frame (see setTheme). */
export function applyTheme({ theme, scheme }, root = globalThis.document?.documentElement) {
  return root ? setTheme(root, { theme, scheme }) : Promise.resolve();
}
