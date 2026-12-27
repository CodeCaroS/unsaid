"use strict";
// The library part of the start page: every finished result as a joinery Card. Filters (joinery's FilterBar,
// Select, Checkbox, FilterChips, ActiveFilters): text, channel, tags (all chosen tags must match), read state.
// The filter lives in the address (?channel=…&tag=…), so a filtered view can be bookmarked.
(() => {
const {el, button, label, readSet, setRead, READ_KEY, clock, toast, copy} = unsaid;
const $ = id => document.getElementById(id);
const TAGS_SHOWN = matchMedia("(max-width: 600px)").matches ? 6 : 16;  // phones: the cards start sooner
const PAGE = 60;                // cards drawn at once; more follow while scrolling
let items = [], showAllTags = false;
let found = [], shown = PAGE;   // the cards that match the filter, and how many of them are drawn
const expanded = new Set();     // cards whose finds are unfolded; kept across redraws
let confirming = false, reloadWanted = false;  // no reload under an open "Remove?" question
let refocus = null;             // after a filter chip is removed: the index of the chip to focus next
const KINDS = {video: "Video", audio: "Recording", slides: "Photo post", image: "Image", pdf: "PDF"};
const plural = (n, one, many) => n + " " + (n === 1 ? one : many);
const handle = c => c === "Own files" ? c : "@" + c.replace(/^@/, "");

const state = { q: "", channel: "", tags: new Set(), hideRead: false, onlyFinds: false };

function loadState() {
  const p = new URLSearchParams(location.search);
  state.q = p.get("q") || ""; state.channel = p.get("channel") || "";
  state.tags = new Set(p.getAll("tag")); state.hideRead = p.get("unread") === "1"; state.onlyFinds = p.get("finds") === "1";
  syncControls();
}
function syncControls() {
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
const changed = () => { shown = PAGE; saveState(); draw(); };

function matches(it, read, skip) {
  if (skip !== "channel" && state.channel && it.channel !== state.channel) return false;
  if (skip !== "tags") for (const t of state.tags) if (!it.tags.includes(t)) return false;
  if (state.hideRead && read.has(it.id)) return false;
  if (state.onlyFinds && (!it.finds.length || it.speech_error)) return false;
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
  const all = el("option", "All channels"); all.value = "";
  sel.replaceChildren(all, ...names.map(n => {
    const o = el("option", handle(n) + " (" + counts.get(n) + ")");
    o.value = n; o.disabled = !counts.get(n) && n !== state.channel; return o;
  }));
  sel.value = state.channel;
}

function chip(t, n, on) {
  const li = el("li");
  const b = el("button", undefined, "jn-chip"); b.type = "button"; b.dataset.value = t; b.dataset.key = "chip-" + t;
  b.setAttribute("aria-pressed", String(on));
  b.append(el("span", "#" + t, "jn-chip__label"), el("span", String(n), "jn-chip__count"));
  li.append(b);
  return li;
}

function drawTags(read) {
  const counts = new Map();
  for (const it of items) if (matches(it, read)) for (const t of it.tags) counts.set(t, (counts.get(t) || 0) + 1);
  let names = [...counts.keys()].filter(t => !state.tags.has(t))
    .sort((a, b) => counts.get(b) - counts.get(a) || a.localeCompare(b));
  const more = names.length - TAGS_SHOWN;
  if (!showAllTags) names = names.slice(0, TAGS_SHOWN);
  const slot = $("tags");
  if (!state.tags.size && !names.length) { slot.replaceChildren(); return; }
  const box = el("div", undefined, "jn-chips"); box.setAttribute("role", "group"); box.setAttribute("aria-labelledby", "tags-label");
  const name = el("span", "Tags", "jn-chips__label"); name.id = "tags-label";
  const ul = el("ul", undefined, "jn-chips__list"); ul.id = "tags-list";
  for (const t of state.tags) ul.append(chip(t, counts.get(t) || 0, true));
  for (const t of names) ul.append(chip(t, counts.get(t), false));
  box.append(name, ul);
  if (more > 0) {
    const b = button(showAllTags ? "Show fewer" : "Show " + more + " more", "jn-button--quiet jn-button--small jn-chips__more",
                     {"aria-expanded": String(showAllTags), "aria-controls": "tags-list", "data-key": "tags-more"});
    b.addEventListener("click", () => { showAllTags = !showAllTags; draw(); });
    box.append(b);
  }
  // joinery's FilterChips toggled the chip; its value is every tag that is pressed now
  box.addEventListener("joinery:change", e => { state.tags = new Set(e.detail); changed(); });
  slot.replaceChildren(box);
}

function drawActive() {
  const parts = [];
  if (state.channel) parts.push(["channel", handle(state.channel)]);
  for (const t of state.tags) parts.push(["tag:" + t, "#" + t]);
  if (state.q) parts.push(["q", "“" + state.q + "”"]);
  if (state.hideRead) parts.push(["unread", "Not read"]);
  if (state.onlyFinds) parts.push(["finds", "With finds"]);
  const slot = $("active");
  if (!parts.length) { slot.replaceChildren(); return; }
  const box = el("div", undefined, "jn-active-filters"); box.setAttribute("role", "group"); box.setAttribute("aria-labelledby", "active-label");
  const name = el("span", "Active filters", "jn-chips__label"); name.id = "active-label";
  const ul = el("ul", undefined, "jn-chips__list");
  for (const [id, text] of parts) {
    const li = el("li"), c = el("span", undefined, "jn-chip jn-chip--input");
    const x = el("button", undefined, "jn-chip__remove"); x.type = "button"; x.dataset.id = id;
    x.setAttribute("aria-label", "Remove " + text);
    const mark = el("span", undefined, "jn-glyph jn-glyph--close"); mark.setAttribute("aria-hidden", "true"); x.append(mark);
    c.append(el("span", text, "jn-chip__label"), x); li.append(c); ul.append(li);
  }
  box.append(name, ul, button("Clear filters", "jn-button--quiet jn-button--small jn-active-filters__clear"));
  box.addEventListener("joinery:remove", e => {
    const id = e.detail;
    refocus = [...box.querySelectorAll(".jn-chip__remove")].findIndex(b => b.dataset.id === id);
    if (id === "channel") state.channel = "";
    else if (id === "q") state.q = "";
    else if (id === "unread") state.hideRead = false;
    else if (id === "finds") state.onlyFinds = false;
    else state.tags.delete(id.slice(4));
    syncControls(); changed();
  });
  box.addEventListener("joinery:clear", () => {
    Object.assign(state, { q: "", channel: "", tags: new Set(), hideRead: false, onlyFinds: false });
    syncControls(); changed(); $("q").focus();
  });
  slot.replaceChildren(box);
}

const pages = n => n === 1 ? "1 page" : n + " pages";

function finds(it) {
  const wrap = el("div", undefined, "jn-card__body");
  if (it.kind === "pdf") { wrap.append(el("p", "PDF" + (it.pages ? " · " + pages(it.pages) : "") + ". Open it to read the text page by page.", "quiet")); return wrap; }
  if (it.kind === "audio" && !it.speech_error) { wrap.append(el("p", "A recording. Open it to read what is said.", "quiet")); return wrap; }
  if (it.speech_error) {
    // Without the speech nothing is known to be unsaid, so no text gets the highlighter
    const note = el("p", undefined, "speech-error");
    note.append(el("span", "Speech not read", "jn-status jn-status--failed"),
      it.kind === "audio" ? "" : it.finds.length ? " These texts were on screen. They may also have been said." : " No text on screen either.");
    wrap.append(note);
    if (it.error && !it.error.startsWith("Speech not read")) wrap.append(el("p", "Reading it again failed: " + it.error, "speech-error"));
    if (!it.finds.length) return wrap;
  }
  if (!it.finds.length) { wrap.append(el("p", "Nothing only shown: everything on screen was also said.", "quiet")); return wrap; }
  const ul = el("ul", undefined, "finds");
  ul.setAttribute("aria-label", it.speech_error ? "On screen, speech not read" : "Shown, never said");
  // While searching, the finds that match come first, so every card shows why it is there
  const q = state.q.toLowerCase();
  const hits = q ? it.finds.filter(f => f.text.toLowerCase().includes(q)) : [];
  const list = q ? [...hits, ...it.finds.filter(f => !hits.includes(f))] : it.finds;
  const base = Math.max(4, hits.length);
  const fill = n => ul.replaceChildren(...list.slice(0, n).map(f => {
    const li = el("li"), b = el("button", undefined, "find" + (hits.includes(f) ? " hit" : ""));
    b.type = "button"; b.title = "Click to copy";
    b.append(it.speech_error ? el("span", f.text) : el("mark", f.text, "jn-mark"), el("span", " (copy)", "jn-sr"));
    b.addEventListener("click", () => copy(f.text, ": " + f.text));
    li.append(b); return li;
  }));
  wrap.append(ul);
  if (it.finds.length > base) {
    const more = button("", "jn-button--quiet jn-button--small", {"data-key": "more-" + it.id});
    const set = open => {
      fill(open ? list.length : base);
      more.setAttribute("aria-expanded", String(open));
      label(more, open ? "Show fewer" : "+" + (it.finds.length - base) + (it.speech_error ? " more on screen" : " more shown, never said"));
    };
    more.addEventListener("click", () => {
      const open = !expanded.has(it.id);
      if (open) expanded.add(it.id); else expanded.delete(it.id);
      set(open);
    });
    set(expanded.has(it.id));
    wrap.append(more);
  } else fill(base);
  return wrap;
}

function card(it, read) {
  const isRead = read.has(it.id);
  const li = el("li");
  const c = el("article", undefined, "jn-card" + (isRead ? " is-read" : ""));
  const titleId = "card-" + it.id;
  c.setAttribute("aria-labelledby", titleId);
  const media = el("div", undefined, "jn-card__media");
  if (it.thumb) {
    const img = el("img", undefined, "jn-card__image");
    img.src = "/results/" + it.id + ".jpg"; img.alt = ""; img.loading = "lazy"; img.decoding = "async";
    media.append(img);
  } else media.append(el("span", "No preview" + (KINDS[it.kind] ? " · " + KINDS[it.kind] : ""), "jn-card__empty"));
  if (it.duration) {
    const d = el("span", undefined, "jn-card__duration");
    d.append(el("span", "Duration ", "jn-sr"), clock(it.duration));
    media.append(d);
  } else if (it.pages) media.append(el("span", pages(it.pages), "jn-card__duration"));
  const h = el("h3", undefined, "jn-card__title"); h.id = titleId;
  const a = el("a", it.title || "Untitled", "jn-card__link"); a.href = "/results/" + it.id; h.append(a);
  const meta = el("p", undefined, "jn-card__meta");
  if (isRead) meta.append(el("span", "Read", "jn-status jn-status--ok"), " ");
  meta.append([handle(it.channel), ...it.tags.slice(0, 4).map(t => "#" + t)].join(" · ")
    + (it.tags.length > 4 ? " +" + (it.tags.length - 4) : ""));
  c.append(media, h, meta, finds(it), actions(it, isRead));
  li.append(c);
  return li;
}

function actions(it, isRead) {
  const foot = el("div", undefined, "jn-card__actions");
  if (it.url && /^https?:\/\//i.test(it.url)) {
    const s = el("a", undefined, "jn-button jn-button--quiet jn-button--small");
    s.href = it.url; s.target = "_blank"; s.rel = "noopener noreferrer";
    s.append(el("span", "Open original", "jn-button__label"));
    foot.append(s);
  }
  if (it.speech_error) {
    const again = button("Read again", "jn-button--quiet jn-button--small",
                         {"data-key": "again-" + it.id, "aria-label": "Read again: " + (it.title || "this video")});
    again.addEventListener("click", async () => {
      const r = await fetch("/api/jobs/" + it.id + "/again", {method: "POST", headers: {"X-Unsaid": "1"}}).catch(() => null);
      if (!r?.ok) { toast("Could not put it back into the queue"); return; }
      const next = found[found.indexOf(it) + 1] || found[found.indexOf(it) - 1];
      setRead(it.id, false); items = items.filter(x => x.id !== it.id); draw(); toast("Back in the queue");
      (next && document.querySelector(`[data-key="read-${next.id}"]`) || $("q")).focus();
      document.dispatchEvent(new CustomEvent("unsaid:queued"));
    });
    foot.append(again);
  }
  if (it.finds.length > 1) {
    const box = el("span", undefined, "jn-copy");
    const b = button("Copy all", "jn-button--quiet jn-button--small jn-copy__button", {"data-key": "all-" + it.id});
    b.dataset.value = asText(it);
    const st = el("span", undefined, "jn-copy__status"); st.setAttribute("role", "status");
    box.append(b, st); foot.append(box);
  }
  const mark = button(isRead ? "Mark as unread" : "Mark as read", "jn-button--quiet jn-button--small", {"data-key": "read-" + it.id});
  mark.addEventListener("click", () => { setRead(it.id, !isRead); draw(); });
  foot.append(mark, removeButton(it));
  return foot;
}

const asText = it => it.title + (it.url ? "\n" + it.url : "") + "\n" + it.finds.map(f => "- " + f.text).join("\n");

// Removing also deletes the stored result's job, so it asks once, inline, without a dialog
function removeButton(it) {
  const box = el("span", undefined, "confirm");
  const ask = button("Remove", "jn-button--quiet jn-button--small",
                     {"data-key": "remove-" + it.id, "aria-label": "Remove " + (it.title || "this video")});
  ask.addEventListener("click", () => {
    confirming = true;
    const yes = button("Yes, remove", "jn-button--danger jn-button--small");
    const no = button("Keep", "jn-button--quiet jn-button--small");
    yes.addEventListener("click", async () => {
      const r = await fetch("/api/jobs/" + it.id, {method: "DELETE", headers: {"X-Unsaid": "1"}});
      confirming = false;
      if (!r.ok) { toast("Could not remove it"); return; }
      setRead(it.id, false); items = items.filter(x => x.id !== it.id); draw(); toast("Removed");
      if (reloadWanted) { reloadWanted = false; load(); }
    });
    no.addEventListener("click", () => {
      confirming = false; box.replaceChildren(ask); ask.focus();
      if (reloadWanted) { reloadWanted = false; load(); }
    });
    box.replaceChildren(el("span", "Remove?", "confirm-q"), yes, no); yes.focus();
  });
  box.append(ask);
  return box;
}

function emptyState(title, text) {
  const box = el("div", undefined, "jn-empty");
  box.append(el("p", title, "jn-empty__title"), el("p", text, "jn-empty__text"));
  return box;
}

function draw() {
  const focusKey = document.activeElement?.dataset?.key;  // everything is rebuilt; keep the keyboard where it was
  const read = readSet();
  drawChannels(read); drawTags(read); drawActive();
  found = items.filter(it => matches(it, read));
  $("total").textContent = items.length ? plural(items.length, "entry", "entries") : "";
  $("result").textContent = items.length ? found.length + " of " + plural(items.length, "entry", "entries") : "";
  $("grid").replaceChildren(...found.slice(0, shown).map(it => card(it, read)));
  drawMore();
  $("lib-empty").replaceChildren(...!items.length
    ? [emptyState("Nothing finished yet", "Finished videos show up here as cards.")]
    : !found.length ? [emptyState("No card matches these filters", "Remove a filter above, or clear them all.")] : []);
  if (refocus !== null) {
    const xs = document.querySelectorAll("#active .jn-chip__remove");
    (xs[Math.min(refocus, xs.length - 1)] || $("q")).focus();
    refocus = null;
  } else if (focusKey) document.querySelector(`[data-key="${focusKey}"]`)?.focus();
}

function drawMore() {
  $("more-box").hidden = found.length <= shown;
  $("more-status").textContent = found.length > shown ? shown + " of " + found.length + " shown" : "";
}
function more() {
  const read = readSet(), from = shown;
  shown += PAGE;
  $("grid").append(...found.slice(from, shown).map(it => card(it, read)));  // the cards above stay as they are
  drawMore();
}
$("more").addEventListener("click", () => {
  const next = $("grid").children.length;
  more();
  // The button may be gone now, or far below: go on with the first new card
  $("grid").children[next]?.querySelector(".jn-card__link")?.focus({preventScroll: true});
});
// Scrolling near the end draws the next cards; the button is for the keyboard. After each batch the box is
// observed anew, so it also fires when it is still in view.
const near = new IntersectionObserver(entries => {
  if (!entries.some(e => e.isIntersecting) || $("more-box").hidden) return;
  more(); near.unobserve($("more-box")); near.observe($("more-box"));
}, {rootMargin: "800px"});
near.observe($("more-box"));

let timer;
$("q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { state.q = $("q").value.trim(); changed(); }, 120); });
$("channel").addEventListener("change", e => { state.channel = e.target.value; changed(); });
$("hide-read").addEventListener("change", e => { state.hideRead = e.target.checked; changed(); });
$("only-finds").addEventListener("change", e => { state.onlyFinds = e.target.checked; changed(); });
window.addEventListener("storage", e => { if (e.key === READ_KEY) draw(); });

function load() {
  return fetch("/api/library").then(r => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(d => { items = d.items; draw(); })
    .catch(e => { $("lib-empty").replaceChildren(emptyState("No connection", String(e.message))); });
}
document.addEventListener("unsaid:finished", () => { if (confirming) reloadWanted = true; else load(); });  // sent by app.js when a video finished or was removed

loadState();
load();
})();
