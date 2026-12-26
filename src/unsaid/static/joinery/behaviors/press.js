// Safari on iOS applies :active only when a touch listener exists (https://web.dev/articles/add-touch-to-your-site).
// joinery's controls turn off the browser's tap flash and show their own pressed state, so without one a tap
// there would show nothing. One empty, passive listener on the document is enough. Importing this file adds
// it (every package and enhance.js do); on the server there is no document and nothing happens.
export const noop = () => {};
globalThis.document?.addEventListener("touchstart", noop, { passive: true });
