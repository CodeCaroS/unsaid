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
}
