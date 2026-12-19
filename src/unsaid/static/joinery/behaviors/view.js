// changeView(update, { direction }): runs update() inside a view transition where the browser has one,
// typed "forward" or "back" so css/motion.css can slide in the right direction.
// Without the API, or under prefers-reduced-motion, the DOM changes at once. Returns a promise for the end.
export const DIRECTIONS = ["forward", "back"];

export function changeView(update, { direction } = {}) {
  if (direction && !DIRECTIONS.includes(direction)) throw new Error(`changeView: direction must be ${DIRECTIONS.join(" or ")}`);
  const doc = typeof document === "undefined" ? null : document;
  const reduce = doc?.defaultView?.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  if (!doc?.startViewTransition || reduce) return Promise.resolve(update());
  let transition;
  try { transition = doc.startViewTransition({ update, types: direction ? [direction] : [] }); }
  catch { transition = doc.startViewTransition(update); } // browsers without transition types
  return transition.finished;
}
