// Range slider: one or two native <input type="range"> on one track. Two thumbs limit each other; the
// fill between them is set through CSS variables (--jn-low, --jn-high as fractions 0 to 1).

/** The values as a list: a number is a single slider, [low, high] a range. */
export const rangeValues = value => (Array.isArray(value) ? value.map(Number) : [Number(value) || 0]);

/** "{value} €" -> "20 €". */
export const rangeText = (format, value) => String(format ?? "{value}").replace("{value}", value);

/** Keeps thumb i from passing its neighbour. Returns the new list of values. */
export function moveThumb(values, i, next) {
  const v = Number(next);
  const out = [...values];
  out[i] = values.length === 2 ? (i === 0 ? Math.min(v, values[1]) : Math.max(v, values[0])) : v;
  return out;
}

/** Sets --jn-low / --jn-high on the track from its inputs. */
export function placeRange(track) {
  if (!track) return;
  const inputs = [...track.querySelectorAll("input[type=range]")];
  const share = input => {
    const min = Number(input.min), max = Number(input.max);
    return max > min ? (Number(input.value) - min) / (max - min) : 0;
  };
  const [a, b] = inputs.map(share);
  track.style.setProperty("--jn-low", String(inputs.length === 2 ? a : 0));
  track.style.setProperty("--jn-high", String(inputs.length === 2 ? b : a));
  // Both inputs span the whole track and the later one lies on top. Once the low thumb is in the upper
  // half (and at the top, where both thumbs meet), it must come up, or the pointer could never move it.
  if (inputs.length === 2) track.toggleAttribute("data-low-on-top", a >= 0.5);
}

/**
 * A tap or click on the track beside the thumbs moves the nearest thumb there, so a single pointer can set
 * any value without dragging (WCAG 2.5.7); the inputs let the pointer through everywhere but on their thumbs.
 * The input gets the value and fires input and change, as when its thumb is moved, and takes focus.
 */
export function createRangeTrack(track) {
  if (!track) return { destroy() {} };
  const click = event => {
    // A drag that started on a thumb ends with a click on the input, not on the track.
    if (event.target !== track) return;
    const inputs = [...track.querySelectorAll("input[type=range]")];
    if (!inputs.length || inputs[0].matches(":disabled")) return;
    const box = track.getBoundingClientRect();
    const thumb = box.height; // the track is as high as a thumb is wide
    let share = Math.min(Math.max((event.clientX - box.left - thumb / 2) / (box.width - thumb), 0), 1);
    if (getComputedStyle(track).direction === "rtl") share = 1 - share;
    const min = Number(inputs[0].min), value = min + share * (Number(inputs[0].max) - min);
    const distance = input => Math.abs(Number(input.value) - value);
    let input = inputs[0];
    // Two thumbs: the nearer one; where both sit on the same spot, the one that can go that way.
    if (inputs[1] && (distance(inputs[1]) < distance(input) || (distance(inputs[1]) === distance(input) && value > Number(input.value)))) input = inputs[1];
    const before = input.value;
    // The prototype's setter, so React notices the change as it does the browser's own.
    Object.getOwnPropertyDescriptor(track.ownerDocument.defaultView.HTMLInputElement.prototype, "value").set.call(input, String(value));
    input.focus({ preventScroll: true });
    if (input.value === before) return;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  };
  track.addEventListener("click", click);
  return { destroy: () => track.removeEventListener("click", click) };
}
