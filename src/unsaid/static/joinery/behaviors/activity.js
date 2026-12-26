// ActivityIndicator: one small glyph per state, each with its own shape (never color alone) and name.
// The states are StatusTag's: neutral (waiting), running, ok (done), failed.

/** Path data in a 16 x 16 box. neutral: an empty ring; running: three dots; ok: a check; failed: a cross. */
export const ACTIVITY_GLYPHS = {
  neutral: "M3 8a5 5 0 1 0 10 0a5 5 0 1 0 -10 0",
  running: "M1.5 8a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0 -3 0M6.5 8a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0 -3 0M11.5 8a1.5 1.5 0 1 0 3 0a1.5 1.5 0 1 0 -3 0",
  ok: "M3 8.5l3.25 3.25l6.75 -7.5",
  failed: "M4 4l8 8M12 4l-8 8",
};

/** The default names, read when no visible label is given. */
export const ACTIVITY_NAMES = { neutral: "Waiting", running: "Running", ok: "Done", failed: "Failed" };

/** The glyph's path; an unknown state falls back to neutral. */
export const activityGlyph = state => ACTIVITY_GLYPHS[state] ?? ACTIVITY_GLYPHS.neutral;
