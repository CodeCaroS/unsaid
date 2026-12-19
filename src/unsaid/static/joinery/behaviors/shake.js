// Shake on error: shake(element) plays the short "no" once on one field after a failed submit.
// It only adds to the error text and aria-invalid, never replaces them. Under reduced motion the CSS plays
// nothing and the error border stays the signal.
export function shake(element) {
  if (!element) return;
  element.removeAttribute("data-shake");
  void element.offsetWidth; // restart the animation when it is already set
  element.setAttribute("data-shake", "");
  const done = () => element.removeAttribute("data-shake");
  element.addEventListener("animationend", done, { once: true });
  setTimeout(done, 1000);
}
