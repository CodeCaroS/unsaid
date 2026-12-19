// Load this as a classic, blocking script in <head>, before the stylesheet:
//   <script src="/node_modules/@codecaros/joinery-core/behaviors/theme-boot.js"></script>
// It applies the stored color mode and theme before the first paint, so a page never flashes
// in the wrong colors before the app starts. An external file, so it runs under a strict CSP
// (script-src 'self') without a nonce. data-key on the script tag changes the storage key.
(function () {
  var root = document.documentElement;
  var key = (document.currentScript && document.currentScript.dataset.key) || "joinery-theme";
  var saved = null;
  try { saved = JSON.parse(localStorage.getItem(key)); } catch (e) { return; }
  if (!saved || typeof saved !== "object") return;
  if (saved.scheme === "light" || saved.scheme === "dark") root.dataset.scheme = saved.scheme;
  // The theme list belongs to the app; here only the shape of a theme name is checked.
  if (typeof saved.theme === "string" && /^[a-z][a-z0-9-]{0,31}$/.test(saved.theme) && saved.theme !== "plain") {
    root.dataset.theme = saved.theme;
  }
})();
