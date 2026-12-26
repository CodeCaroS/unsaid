// Rating: the steps 1..max, and the words a shown rating is read as.
export const ratingSteps = (max = 5) => Array.from({ length: Math.max(1, Math.round(max)) }, (_, i) => i + 1);
/** How many stars are filled for a shown value: rounded to the nearest whole star, within 0..max. */
export const ratingFilled = (value, max = 5) => Math.min(Math.max(Math.round(value ?? 0), 0), max);
/** "4 of 5", or text with {value} and {max} in it ("{value} von {max} Sternen"). */
export const ratingText = (value, max = 5, text = "{value} of {max}") => text.replace("{value}", String(value ?? 0)).replace("{max}", String(max));
