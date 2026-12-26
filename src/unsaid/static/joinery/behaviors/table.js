// Table sorting, shared by every renderer: sortRows(rows, column, direction) returns a new, stably sorted
// list. Numeric columns compare numbers (an empty or non-numeric value counts as the lowest); the others
// compare text without case. joinery.helpers.sort_rows does the same in Python, so the server renders
// the same order. cellText gives the text shown in a cell.

export const SORT_TEXTS = { ascending: "ascending", descending: "descending" };

export function cellText(value) {
  return value === undefined || value === null ? "" : String(value);
}

function sortKey(value, numeric) {
  if (numeric) {
    const n = value === "" || value === null || value === undefined || typeof value === "boolean" ? NaN : Number(value);
    return Number.isNaN(n) ? -Infinity : n;
  }
  return cellText(value).toLowerCase();
}

/** rows sorted by column.key; direction "ascending" or "descending"; anything else keeps the order. */
export function sortRows(rows, column, direction) {
  if (!column || (direction !== "ascending" && direction !== "descending")) return [...rows];
  const sign = direction === "descending" ? -1 : 1;
  return rows
    .map((row, i) => ({ row, i, k: sortKey(row[column.key], column.numeric) }))
    .sort((a, b) => (a.k < b.k ? -sign : a.k > b.k ? sign : a.i - b.i))
    .map(x => x.row);
}

/** The next direction when a header is pressed: ascending first, then it flips. */
export function nextDirection(sort, key) {
  return sort?.key === key && sort.direction === "ascending" ? "descending" : "ascending";
}
