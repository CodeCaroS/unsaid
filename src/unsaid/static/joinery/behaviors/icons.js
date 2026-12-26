// The named icons: the built-in set (icon-paths.js) and whatever the app puts in its place. Icon and every
// iconStart, iconEnd and icon that is a name draws from here, so one call swaps an icon everywhere.
import { ICON_PATHS } from "./icon-paths.js";

const own = new Map();

/**
 * Replaces icons by name, or adds names of your own. Call it once, before the first render (on the server too).
 * Each value is one of:
 *   "fa-solid fa-xmark"              classes of an icon font: drawn as <i class="…">
 *   { icon: [w, h, …, path] }        an icon object of Font Awesome's SVG packages (faXmark)
 *   { viewBox, paths, filled }       your own paths; filled false (the default) draws them as strokes
 *   ["M4 12L20 12"]                  stroke paths on a 24px grid, as in the built-in set
 */
export function setIcons(icons) {
  for (const [name, icon] of Object.entries(icons)) own.set(name, icon);
}

/** How to draw a name: { className } or { viewBox, paths, filled }, null when no icon has that name. */
export function iconDrawing(name) {
  const icon = own.get(name) ?? (Object.hasOwn(ICON_PATHS, name) ? ICON_PATHS[name] : null);
  if (!icon) return null;
  if (typeof icon === "string") return { className: icon };
  if (Array.isArray(icon)) return { viewBox: "0 0 24 24", paths: icon, filled: false };
  if (icon.icon) {
    // Font Awesome draws to the edge of its box; a margin of a twelfth, as on a 24px grid, makes both look the same size.
    const [width, height, , , path] = icon.icon, pad = Math.round(height / 12);
    return { viewBox: `${-pad} ${-pad} ${width + 2 * pad} ${height + 2 * pad}`, paths: [path].flat(), filled: true };
  }
  return { viewBox: icon.viewBox ?? "0 0 24 24", paths: icon.paths, filled: Boolean(icon.filled) };
}
