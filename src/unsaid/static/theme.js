"use strict";
// Loaded in <head> so the saved theme is applied before the page is drawn.
// Any [data-theme-switch] gets two buttons, plain and blue; the pressed one is the current theme.
(() => {
  const root = document.documentElement;
  const apply = t => { if (t === "blue") root.dataset.theme = t; else delete root.dataset.theme; };
  let saved = null;
  try { saved = localStorage.getItem("unsaid-theme"); } catch { /* storage off */ }
  apply(saved);
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-theme-switch]").forEach(box => {
      box.setAttribute("role", "group");
      box.setAttribute("aria-label", "Theme");
      const buttons = ["plain", "blue"].map(name => {
        const b = document.createElement("button");
        b.type = "button"; b.textContent = name; b.dataset.name = name;
        b.addEventListener("click", () => {
          apply(name);
          try { localStorage.setItem("unsaid-theme", name); } catch { /* lasts until reload */ }
          sync();
        });
        return b;
      });
      const sync = () => buttons.forEach(b =>
        b.setAttribute("aria-pressed", String((root.dataset.theme || "plain") === b.dataset.name)));
      box.replaceChildren(...buttons); sync();
    });
  });
})();
