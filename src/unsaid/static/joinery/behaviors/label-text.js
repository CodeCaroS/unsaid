// The words of an element without its decoration: the text of everything not hidden from screen readers. An icon
// beside a label can be a character or an svg with a title; it must not count for first letters or be announced.
export function labelText(el) {
  if (!el) return "";
  if (!el.querySelector('[aria-hidden="true"]')) return el.textContent;
  const copy = el.cloneNode(true);
  copy.querySelectorAll('[aria-hidden="true"]').forEach(node => node.remove());
  return copy.textContent;
}
