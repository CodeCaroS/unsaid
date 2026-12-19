"use strict";
// Loaded in <head> so the saved theme is applied before the page is drawn. Any [data-theme-toggle] switches it.
(() => {
  const root = document.documentElement;
  const apply = t => { if (t) root.dataset.theme = t; else delete root.dataset.theme; };
  let saved = null;
  try { saved = localStorage.getItem("unsaid-theme"); } catch { /* storage off */ }
  apply(saved);
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-theme-toggle]").forEach(b => {
      const label = () => { b.textContent = root.dataset.theme === "blue" ? "Theme: blue" : "Theme: plain"; };
      label();
      b.addEventListener("click", () => {
        const next = root.dataset.theme === "blue" ? null : "blue";
        apply(next);
        try { if (next) localStorage.setItem("unsaid-theme", next); else localStorage.removeItem("unsaid-theme"); }
        catch { /* storage off: the choice lasts until reload */ }
        label();
      });
    });
  });
})();
