// AspectRatio and ImageGrid: the ratio as a class, so no style attribute is needed (strict CSP).
export const RATIOS = ["1/1", "4/3", "3/2", "16/9", "3/4", "9/16"];
/** "16/9" -> "16-9"; a ratio joinery has no class for falls back to 16/9 (or the given fallback). */
export const ratioClass = (ratio, fallback = "16/9") => (RATIOS.includes(ratio) ? ratio : fallback).replace("/", "-");
