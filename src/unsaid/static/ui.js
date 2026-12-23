"use strict";
// Shared by every page: small DOM helpers, the read list, the toast and the look switch.
// The components are joinery's (static/joinery, see scripts/vendor-joinery.sh): this file writes their
// documented markup, and joinery's auto.js wires it, also when it is added later.
const unsaid = (() => {
  function el(tag, text, cls) {
    const e = document.createElement(tag);
    if (text !== undefined && text !== null) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }

  function button(text, cls = "jn-button--secondary jn-button--small", attrs = {}) {
    const b = el("button", undefined, "jn-button " + cls); b.type = "button";
    b.append(el("span", text, "jn-button__label"));
    for (const [k, v] of Object.entries(attrs)) b.setAttribute(k, v);
    return b;
  }
  const label = (b, text) => { b.querySelector(".jn-button__label").textContent = text; };

  async function call(url, opts = {}) {
    opts.headers = Object.assign({"X-Unsaid": "1"}, opts.headers || {});
    const r = await fetch(url, opts);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : r.statusText);
    return d;
  }

  // Like call(), with the progress of the upload in percent, which fetch() does not report
  function upload(url, body, onProgress) {
    return new Promise((resolve, reject) => {
      const x = new XMLHttpRequest();
      x.open("POST", url); x.setRequestHeader("X-Unsaid", "1");
      x.upload.addEventListener("progress", e => { if (e.lengthComputable) onProgress(Math.floor(100 * e.loaded / e.total)); });
      x.addEventListener("load", () => {
        let d = {};
        try { d = JSON.parse(x.responseText); } catch { /* no JSON: the status text has to do */ }
        if (x.status >= 200 && x.status < 300) resolve(d);
        else reject(new Error(typeof d.detail === "string" ? d.detail : x.statusText || "Upload failed"));
      });
      x.addEventListener("error", () => reject(new Error("The upload was interrupted. Is unsaid still running, and is there enough disk space?")));
      x.send(body);
    });
  }

  // "Read" is the user's own bookkeeping (taken over into notes), so it lives in this browser
  const READ_KEY = "unsaid-read";
  function readSet() { try { return new Set(JSON.parse(localStorage.getItem(READ_KEY) || "[]")); } catch { return new Set(); } }
  function setRead(id, on) {
    const s = readSet(); if (on) s.add(id); else s.delete(id);
    try { localStorage.setItem(READ_KEY, JSON.stringify([...s])); } catch { /* storage off */ }
  }

  const clock = t => t == null ? "" : Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");

  // Short confirmations ("Copied") in joinery's toast at the bottom edge, seen wherever the page is scrolled
  function toast(text) {
    const t = document.getElementById("toast");
    if (!t) return;
    if (!t.joinery) { t.textContent = text; return; }  // joinery not loaded yet: still announced
    t.joinery.set("message", text); t.joinery.set("open", true);
  }

  async function copy(text, what) {
    try { await navigator.clipboard.writeText(text); toast("Copied" + what); }
    catch { toast("The browser did not allow copying. Select the text and press Ctrl + C."); }
  }

  // joinery's ThemeSwitch: light, dark or the system setting, and the theme. Stored under one key, which
  // theme-boot.js (data-key in <head>) reads before the first paint.
  const THEMES = ["plain", "blue", "contrast", "csv", "pencil"];
  function lookSwitch() {
    const box = el("div", undefined, "jn-theme-switch"); box.dataset.storageKey = "unsaid-look";
    const group = (name, options) => {
      const g = el("div", undefined, "jn-segmented"); g.setAttribute("role", "group"); g.setAttribute("aria-label", name);
      for (const [value, text] of options) {
        const o = el("button", text, "jn-segmented__option"); o.type = "button"; o.dataset.value = value;
        o.setAttribute("aria-pressed", "false"); g.append(o);
      }
      return g;
    };
    box.append(group("Color mode", [["light", "Light"], ["dark", "Dark"], ["system", "System"]]),
               group("Theme", THEMES.map(t => [t, t])));
    return box;
  }
  document.querySelectorAll("[data-look]").forEach(slot => slot.append(lookSwitch()));

  return {el, button, label, call, upload, readSet, setRead, READ_KEY, clock, toast, copy};
})();
