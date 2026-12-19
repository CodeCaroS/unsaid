"use strict";
// The library part of the start page: every finished result as a card. Filters: text, channel, tags (all chosen tags must match), read state.
// The filter lives in the address (?channel=…&tag=…), so a filtered view can be bookmarked.
(() => {  // own scope: app.js on the same page has helpers with the same names
const $ = id => document.getElementById(id);
const READ_KEY = "unsaid-read";
const TAGS_SHOWN = matchMedia("(max-width: 600px)").matches ? 6 : 16;  // phones: the cards start sooner
let items = [], showAllTags = false;
const expanded = new Set();     // cards whose finds are unfolded; kept across redraws
let confirming = false, reloadWanted = false;  // no reload under an open "Remove?" question

function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined && text !== null) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
function readSet() { try { return new Set(JSON.parse(localStorage.getItem(READ_KEY) || "[]")); } catch { return new Set(); } }
function setRead(id, on) {
  const s = readSet(); if (on) s.add(id); else s.delete(id);
  try { localStorage.setItem(READ_KEY, JSON.stringify([...s])); } catch { /* storage off */ }
}
const clock = t => t == null ? "" : Math.floor(t / 60) + ":" + String(Math.round(t % 60)).padStart(2, "0");
const KINDS = {video: "Video", slides: "Photo post", image: "Image"};
const plural = (n, one, many) => n + " " + (n === 1 ? one : many);

const state = { q: "", channel: "", tags: new Set(), hideRead: false, onlyFinds: false };

function loadState() {
  const p = new URLSearchParams(location.search);
  state.q = p.get("q") || ""; state.channel = p.get("channel") || "";
  state.tags = new Set(p.getAll("tag")); state.hideRead = p.get("unread") === "1"; state.onlyFinds = p.get("finds") === "1";
  $("q").value = state.q; $("hide-read").checked = state.hideRead; $("only-finds").checked = state.onlyFinds;
}
function saveState() {
  const p = new URLSearchParams();
  if (state.q) p.set("q", state.q);
  if (state.channel) p.set("channel", state.channel);
  for (const t of state.tags) p.append("tag", t);
  if (state.hideRead) p.set("unread", "1");
  if (state.onlyFinds) p.set("finds", "1");
  const qs = p.toString();
  history.replaceState(null, "", qs ? "?" + qs : location.pathname);
}

function matches(it, read, skip) {
  if (skip !== "channel" && state.channel && it.channel !== state.channel) return false;
  if (skip !== "tags") for (const t of state.tags) if (!it.tags.includes(t)) return false;
  if (state.hideRead && read.has(it.id)) return false;
  if (state.onlyFinds && !it.finds.length) return false;
  if (state.q) {
    const q = state.q.toLowerCase();
    const hay = [it.title, it.channel, ...it.tags, ...it.finds.map(f => f.text)].join("\n").toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}

// Counts next to each channel and tag say how many cards you would see after choosing it
function drawChannels(read) {
  const counts = new Map();
  for (const it of items) if (matches(it, read, "channel")) counts.set(it.channel, (counts.get(it.channel) || 0) + 1);
  for (const it of items) if (!counts.has(it.channel)) counts.set(it.channel, 0);
  const sel = $("channel");
  const names = [...counts.keys()].sort((a, b) => counts.get(b) - counts.get(a) || a.localeCompare(b));
  const all = el("option", "all channels"); all.value = "";
  sel.replaceChildren(all, ...names.map(n => {
    const o = el("option", (n === "Own files" ? n : "@" + n.replace(/^@/, "")) + " (" + counts.get(n) + ")");
    o.value = n; o.disabled = !counts.get(n) && n !== state.channel; return o;
  }));
  sel.value = state.channel;
}

function drawTags(read) {
  const counts = new Map();
  for (const it of items) if (matches(it, read)) for (const t of it.tags) counts.set(t, (counts.get(t) || 0) + 1);
  let names = [...counts.keys()].filter(t => !state.tags.has(t))
    .sort((a, b) => counts.get(b) - counts.get(a) || a.localeCompare(b));
  const more = names.length - TAGS_SHOWN;
  if (!showAllTags) names = names.slice(0, TAGS_SHOWN);
  const box = $("tags"); box.replaceChildren();
  if (!state.tags.size && !names.length) { box.hidden = true; return; }
  box.hidden = false;
  box.append(el("span", "Tags", "tags-label"));
  for (const t of state.tags) box.append(tagChip(t, counts.get(t) || 0, true));
  for (const t of names) box.append(tagChip(t, counts.get(t), false));
  if (more > 0) {
    const b = el("button", showAllTags ? "Show fewer tags" : "Show " + more + " more tags", "secondary small-btn");
    b.type = "button"; b.addEventListener("click", () => { showAllTags = !showAllTags; draw(); });
    box.append(b);
  }
}
function tagChip(t, n, on) {
  const b = el("button", "#" + t, "chip"); b.type = "button"; b.dataset.key = "chip-" + t;
  b.setAttribute("aria-pressed", String(on));
  // The name starts with what is visible (WCAG 2.5.3); the rest is for screen readers only
  const count = el("span", on ? "×" : String(n), "n");
  if (on) count.setAttribute("aria-hidden", "true");
  b.append(" ", count, el("span", on ? " remove this filter" : n === 1 ? " card" : " cards", "sr-only"));
  b.addEventListener("click", () => { toggleTag(t); });
  return b;
}
function toggleTag(t) {
  if (state.tags.has(t)) state.tags.delete(t); else state.tags.add(t);
  saveState(); draw();
}

function drawActive(shown) {
  const parts = [];
  if (state.channel) parts.push("@" + state.channel);
  for (const t of state.tags) parts.push("#" + t);
  if (state.q) parts.push("“" + state.q + "”");
  if (state.hideRead) parts.push("unread");
  if (state.onlyFinds) parts.push("with finds");
  const box = $("active");
  box.hidden = !parts.length; box.replaceChildren();
  if (!parts.length) return;
  box.append(el("span", plural(shown, "card", "cards") + " for " + parts.join(" · ")));
  const clear = el("button", "Clear filters", "link"); clear.type = "button";
  clear.addEventListener("click", () => {
    Object.assign(state, { q: "", channel: "", tags: new Set(), hideRead: false, onlyFinds: false });
    $("q").value = ""; $("hide-read").checked = false; $("only-finds").checked = false;
    saveState(); draw();
  });
  box.append(clear);
}

function card(it, read) {
  const isRead = read.has(it.id);
  const c = el("article", undefined, "card" + (isRead ? " is-read" : ""));
  const link = el("a", undefined, "thumb"); link.href = "/results/" + it.id;
  link.setAttribute("aria-hidden", "true"); link.tabIndex = -1;
  if (it.thumb) {
    const img = el("img"); img.src = "/results/" + it.id + ".jpg"; img.alt = ""; img.loading = "lazy"; img.decoding = "async";
    link.append(img);
  } else {
    const none = el("span", undefined, "no-thumb");
    none.append(el("span", "No preview", "np-title"), el("span", KINDS[it.kind] || "", "np-kind"));
    link.append(none);
  }
  if (it.duration) link.append(el("span", clock(it.duration), "dur"));
  c.append(link);

  const body = el("div", undefined, "card-body");
  const by = el("p", undefined, "by");
  const ch = el("button", it.channel === "Own files" ? it.channel : "@" + it.channel, "link");
  ch.type = "button"; ch.title = "Show only this channel";
  ch.addEventListener("click", () => { state.channel = state.channel === it.channel ? "" : it.channel; saveState(); draw(); });
  by.append(ch);
  if (isRead) by.append(el("span", "read", "badge"));
  body.append(by);
  const h = el("h3"); const a = el("a", it.title || "Untitled"); a.href = "/results/" + it.id; h.append(a);
  body.append(h);

  if (it.finds.length) {
    const ul = el("ul", undefined, "card-finds");
    ul.setAttribute("aria-label", "Shown, never said");
    // While searching, the finds that match come first, so every card shows why it is there
    const q = state.q.toLowerCase();
    const hits = q ? it.finds.filter(f => f.text.toLowerCase().includes(q)) : [];
    const finds = q ? [...hits, ...it.finds.filter(f => !hits.includes(f))] : it.finds;
    const base = Math.max(4, hits.length);
    const fill = n => ul.replaceChildren(...finds.slice(0, n).map(f => {
      const li = el("li"), b = el("button", f.text, "find " + f.kind);
      b.type = "button"; b.title = "Click to copy";
      if (hits.includes(f)) b.classList.add("hit");
      b.addEventListener("click", () => copy(f.text, ": " + f.text));
      li.append(b); return li;
    }));
    body.append(ul);
    if (it.finds.length > base) {
      const more = el("button", "", "link more-finds");
      more.type = "button"; more.dataset.key = "more-" + it.id;
      const set = open => {
        fill(open ? finds.length : base);
        more.setAttribute("aria-expanded", String(open));
        more.textContent = open ? "Show fewer" : "+" + (it.finds.length - base) + " more shown, never said";
      };
      more.addEventListener("click", () => {
        const open = !expanded.has(it.id);
        if (open) expanded.add(it.id); else expanded.delete(it.id);
        set(open);
      });
      set(expanded.has(it.id));
      body.append(more);
    } else fill(base);
  } else body.append(el("p", "Nothing only shown: everything on screen was also said.", "quiet small"));

  if (it.tags.length) {
    const tags = el("p", undefined, "card-tags");
    it.tags.slice(0, 6).forEach(t => {
      const b = el("button", "#" + t, "tag" + (state.tags.has(t) ? " on" : "")); b.type = "button";
      b.addEventListener("click", () => toggleTag(t)); tags.append(b);
    });
    if (it.tags.length > 6) tags.append(el("span", "+" + (it.tags.length - 6), "quiet small"));
    body.append(tags);
  }

  const foot = el("p", undefined, "card-foot");
  if (it.url && /^https?:\/\//i.test(it.url)) {
    const s = el("a", "Open original", "src"); s.href = it.url; s.target = "_blank"; s.rel = "noopener noreferrer"; foot.append(s);
  }
  if (it.finds.length > 1) {
    const all = el("button", "Copy all", "link"); all.type = "button"; all.dataset.key = "all-" + it.id;
    all.addEventListener("click", () => copy(asText(it), " all " + it.finds.length + " lines"));
    foot.append(all);
  }
  const mark = el("button", isRead ? "Mark as unread" : "Mark as read", "link"); mark.type = "button";
  mark.dataset.key = "read-" + it.id;
  mark.addEventListener("click", () => { setRead(it.id, !isRead); draw(); });
  foot.append(mark, removeButton(it));
  body.append(foot);
  c.append(body);
  return c;
}

async function copy(text, what) {
  try { await navigator.clipboard.writeText(text); unsaidToast("Copied" + what); }
  catch { unsaidToast("The browser did not allow copying", "error"); }
}
const asText = it => it.title + (it.url ? "\n" + it.url : "") + "\n" + it.finds.map(f => "- " + f.text).join("\n");

// Removing also deletes the stored result's job, so it asks once, inline, without a dialog
function removeButton(it) {
  const box = el("span", undefined, "actions-remove");
  const ask = el("button", "Remove", "link"); ask.type = "button"; ask.dataset.key = "remove-" + it.id;
  ask.setAttribute("aria-label", "Remove " + (it.title || "this video"));
  ask.addEventListener("click", () => {
    confirming = true;
    const yes = el("button", "Yes, remove", "link danger"); yes.type = "button";
    const no = el("button", "Keep", "link"); no.type = "button";
    yes.addEventListener("click", async () => {
      const r = await fetch("/api/jobs/" + it.id, {method: "DELETE", headers: {"X-Unsaid": "1"}});
      confirming = false;
      if (!r.ok) { unsaidToast("Could not remove it", "error"); return; }
      setRead(it.id, false); items = items.filter(x => x.id !== it.id); draw(); unsaidToast("Removed");
      if (reloadWanted) { reloadWanted = false; load(); }
    });
    no.addEventListener("click", () => {
      confirming = false; box.replaceChildren(ask); ask.focus();
      if (reloadWanted) { reloadWanted = false; load(); }
    });
    box.replaceChildren(el("span", "Remove?", "small"), yes, no); yes.focus();
  });
  box.append(ask);
  return box;
}

function draw() {
  const focusKey = document.activeElement?.dataset?.key;  // everything is rebuilt; keep the keyboard where it was
  const read = readSet();
  drawChannels(read); drawTags(read);
  const shown = items.filter(it => matches(it, read));
  $("total").textContent = items.length ? plural(items.length, "entry", "entries") : "";
  drawActive(shown.length);
  const grid = $("grid"); grid.replaceChildren(...shown.map(it => card(it, read)));
  if (focusKey) document.querySelector(`[data-key="${focusKey}"]`)?.focus();
  $("lib-msg").textContent = !items.length ? "Nothing finished yet. Finished videos show up here as cards."
    : !shown.length ? "No card matches these filters." : "";
}

let timer;
$("q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { state.q = $("q").value.trim(); saveState(); draw(); }, 120); });
$("channel").addEventListener("change", e => { state.channel = e.target.value; saveState(); draw(); });
$("hide-read").addEventListener("change", e => { state.hideRead = e.target.checked; saveState(); draw(); });
$("only-finds").addEventListener("change", e => { state.onlyFinds = e.target.checked; saveState(); draw(); });
window.addEventListener("storage", e => { if (e.key === READ_KEY) draw(); });

function load() {
  return fetch("/api/library").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(d => { items = d.items; draw(); })
    .catch(e => { $("lib-msg").textContent = "No connection: " + e.message; });
}
document.addEventListener("unsaid:finished", () => { if (confirming) reloadWanted = true; else load(); });  // sent by app.js when a video finished or was removed

loadState();
load();
})();
