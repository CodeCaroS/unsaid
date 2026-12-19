"use strict";
// Short confirmations ("Copied") appear at the bottom edge, so they are seen wherever the page is scrolled.
window.unsaidToast = (text, kind = "ok") => {
  let t = document.getElementById("toast");
  if (!t) {
    t = document.createElement("div"); t.id = "toast"; t.setAttribute("role", "status"); t.setAttribute("aria-live", "polite");
    document.body.append(t);
  }
  t.textContent = text; t.className = "toast " + kind + " on";
  clearTimeout(window.unsaidToast.timer);
  window.unsaidToast.timer = setTimeout(() => t.classList.remove("on"), kind === "ok" ? 2500 : 6000);
};
// Loaded in <head> so the saved theme is applied before the page is drawn.
// Any [data-theme-switch] gets two buttons, plain and blue; the pressed one is the current theme.
// Loaded in <head> so the saved look is applied before the page is drawn. Two choices, kept in this browser:
// mode (light, dark, or auto = follow the system) and theme (plain or blue). [data-theme-switch] gets both.
(() => {
  const root = document.documentElement;
  const read = k => { try { return localStorage.getItem(k); } catch { return null; } };
  const save = (k, v) => { try { localStorage.setItem(k, v); } catch { /* lasts until reload */ } };
  const set = {
    theme: v => { if (v === "blue") root.dataset.theme = v; else delete root.dataset.theme; },
    mode: v => { if (v === "light" || v === "dark") root.dataset.mode = v; else delete root.dataset.mode; },
  };
  set.theme(read("unsaid-theme")); set.mode(read("unsaid-mode"));
  const current = { theme: () => root.dataset.theme || "plain", mode: () => root.dataset.mode || "auto" };
  const CHOICES = [
    ["mode", "Light or dark", [["light", "Light"], ["dark", "Dark"], ["auto", "Auto", "Follow the system setting"]]],
    ["theme", "Colours", [["plain", "Plain"], ["blue", "Blue"]]],
  ];
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-theme-switch]").forEach(slot => {
      const wrap = document.createElement("span"); wrap.className = "switches";
      for (const [key, label, options] of CHOICES) {
        const box = document.createElement("span");
        box.className = "switch"; box.setAttribute("role", "group"); box.setAttribute("aria-label", label);
        const buttons = options.map(([value, text, title]) => {
          const b = document.createElement("button");
          b.type = "button"; b.textContent = text; b.dataset.value = value; if (title) b.title = title;
          b.addEventListener("click", () => { set[key](value); save("unsaid-" + key, value); sync(); });
          return b;
        });
        const sync = () => buttons.forEach(b => b.setAttribute("aria-pressed", String(current[key]() === b.dataset.value)));
        box.append(...buttons); sync(); wrap.append(box);
      }
      slot.replaceWith(wrap);
    });
  });
})();
