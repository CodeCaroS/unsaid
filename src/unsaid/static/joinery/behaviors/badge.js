// Badge: the number on screen is capped ("99+"); the text read out keeps the full count.
export const badgeShown = (count, max = 99) => (count > max ? `${max}+` : String(count));
export const badgeSpoken = (count, label) => (label ? `${count} ${label}` : String(count));
