"use strict";
// The queue part of the start page: adding links and files, and what is not finished yet.
// Finished videos are cards in the library below (library.js).
const NAMES = {running: "Running", failed: "Failed", pending: "Waiting", duplicate: "Duplicates"};
const STATE = {running: "reading", failed: "failed", pending: "waiting", done: "done", duplicate: "duplicate"};
const ORDER = ["running", "failed", "pending", "duplicate"];
const FOLD = {pending: 3, duplicate: 0};  // a long queue folds, so the library stays in view  // rows shown before "show all"
let lastDone = null, lastDrawn = "";
const open = new Set();        // groups the user unfolded; kept across refreshes
const $ = id => document.getElementById(id);

// ---------------------------------------------------------------- small helpers

async function call(url, opts = {}) {
  opts.headers = Object.assign({"X-Unsaid": "1"}, opts.headers || {});
  const r = await fetch(url, opts);
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : r.statusText);
  return d;
}

function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}

function say(t, kind = "ok") {
  const m = $("msg"); m.textContent = t; m.className = t ? kind : "";
  clearTimeout(say.timer); if (kind === "ok" && t) say.timer = setTimeout(() => say(""), 6000);
}

const safeLink = url => /^https?:\/\//i.test(url) ? url : null;
const host = url => new URL(url).hostname.replace(/^www\./, "");

function duration(s) {
  if (s < 90) return "less than 2 minutes";
  const m = Math.round(s / 60);
  if (m < 90) return "about " + m + " minutes";
  const h = Math.floor(m / 60), r = m % 60;
  return "about " + h + " h" + (r ? " " + r + " min" : "");
}

// "Read" is the user's own bookkeeping (taken over into notes), so it lives in this browser
const READ_KEY = "unsaid-read";
function readSet() { try { return new Set(JSON.parse(localStorage.getItem(READ_KEY) || "[]")); } catch { return new Set(); } }
function setRead(id, on) {
  const s = readSet(); if (on) s.add(id); else s.delete(id);
  try { localStorage.setItem(READ_KEY, JSON.stringify([...s])); } catch { /* storage off */ }
}

// What to do about the errors people actually run into, in plain words
const HINTS = [
  [/private|login|log in|sign in|not available|removed|deleted|404/i, "The video is private, deleted or not reachable without logging in."],
  [/^Refused/i, "unsaid refuses this link on purpose (see the README, section Security)."],
  [/unsupported|no supported video|extractor/i, "The site changed or is not supported. Updating yt-dlp often helps (see Troubleshooting in the README)."],
  [/memory|killed|MemoryError/i, "The worker ran out of memory. Give Docker more memory or use a smaller model."],
  [/timed? ?out|timeout|connection/i, "The connection failed. Retry later."],
];
const hint = err => (HINTS.find(([re]) => re.test(err)) || [null, ""])[1];

function action(text, fn, cls = "x") {
  const b = el("button", text, cls); b.type = "button"; b.addEventListener("click", fn); return b;
}

function removeButton(j) {
  // Removing also deletes the upload, so it asks once, inline, without a dialog
  const box = el("span", undefined, "actions-remove");
  const ask = action("Remove", () => {
    box.replaceChildren(el("span", "Remove?", "small"),
      action("Yes", async () => {
        try { await call("/api/jobs/" + j.id, {method: "DELETE"}); setRead(j.id, false); refresh(); }
        catch (e) { say(e.message, "error"); }
      }, "x danger"),
      action("No", () => box.replaceChildren(ask), "x"));
    box.querySelector(".danger").focus();
  });
  ask.setAttribute("aria-label", "Remove #" + j.id + " from the queue"); ask.dataset.key = "remove-" + j.id;
  box.append(ask);
  return box;
}

function row(j, group) {
  const li = el("li", undefined, j.state);
  const body = el("div", undefined, "body");
  const url = safeLink(j.input);
  const head = el("div", undefined, "head");
  if (j.state !== "done") head.append(el("span", STATE[j.state], "state " + j.state));
  const name = el("span", j.title || j.input);
  head.append(name);
  if (url && j.title) {
    const src = el("a", host(url), "src"); src.href = url; src.target = "_blank"; src.rel = "noopener noreferrer";
    head.append(src);
  }
  body.append(head);
  if (j.state === "running") body.append(el("div", "downloading and reading, this takes about as long as the video", "quiet small"));
  if (j.state === "duplicate") body.append(el("div", "same video as another link in the queue", "quiet small"));
  if (j.error && j.state !== "done") {
    body.append(el("div", j.error + " (attempt " + j.attempts + ")", "err"));
    if (hint(j.error)) body.append(el("div", hint(j.error), "small"));
  }
  li.append(body);

  const acts = el("div", undefined, "actions");
  if (j.state !== "running") acts.append(removeButton(j));
  li.append(acts);
  return li;
}

// ---------------------------------------------------------------- page

function progress(d) {
  const c = d.counts, work = c.done + c.pending + c.running + c.failed;
  const parts = ["running", "failed", "pending"].filter(s => c[s]).map(s => c[s] + " " + NAMES[s].toLowerCase());
  const text = work ? c.done + " of " + work + " done" + (parts.length ? " · " + parts.join(" · ") : "")
    : "Nothing in the queue yet.";
  if ($("counts").textContent !== text) $("counts").textContent = text;  // announced only when it changes
  $("eta").textContent = d.eta ? "· " + duration(d.eta) + " left" : "";
  const bar = $("bar");
  bar.hidden = !(c.pending || c.running);
  bar.setAttribute("aria-valuenow", String(Math.round(100 * c.done / Math.max(1, work))));
  bar.firstElementChild.style.width = (100 * c.done / Math.max(1, work)) + "%";
  $("retry").hidden = !c.failed;
}

function group(state, items) {
  const frag = document.createDocumentFragment();
  if (!items.length) return frag;
  const limit = open.has(state) ? Infinity : FOLD[state] ?? Infinity;
  const head = el("h2", NAMES[state] + " · " + items.length);
  frag.append(head);
  if (limit === 0) {
    head.append(" ", action("show", () => { open.add(state); refresh(); }, "link small"));
    return frag;
  }
  const ul = el("ul", undefined, "jobs");
  items.slice(0, limit).forEach(j => ul.append(row(j, state)));
  frag.append(ul);
  if (items.length > limit) {
    frag.append(action("Show all " + items.length, () => { open.add(state); refresh(); }, "link more"));
  } else if (open.has(state) && FOLD[state] !== undefined) {
    frag.append(action("Show fewer", () => { open.delete(state); refresh(); }, "link more"));
  }
  return frag;
}

async function refresh() {
  let d;
  try { d = await call("/api/status"); } catch (e) { say("No connection to unsaid: " + e.message, "error"); return; }
  progress(d);
  const by = {running: [], failed: [], pending: [], duplicate: []};
  for (const j of d.jobs) if (by[j.state]) by[j.state].push(j);
  // A video that just finished becomes a card in the library
  if (d.counts.done !== lastDone) {
    if (lastDone !== null) document.dispatchEvent(new CustomEvent("unsaid:finished"));
    lastDone = d.counts.done;
  }
  // Rebuild only when something changed, and never under an open "Remove?" question
  const groups = $("groups");
  const drawn = JSON.stringify([d.jobs.filter(j => j.state !== "done"), [...open]]);
  if (drawn === lastDrawn || groups.querySelector(".danger")) return footer(d);
  lastDrawn = drawn;
  const focusKey = document.activeElement?.dataset?.key;
  groups.replaceChildren();
  if (!d.jobs.length) {
    const e = el("ol", undefined, "empty");
    ["Paste one or more links above, or drop files on this page.",
     "unsaid downloads each video and reads the speech and the text on screen.",
     "Every finished video becomes a card in the library below. What was shown but never said is marked; " +
     "click a marked line to copy it, and mark a video as read once you have taken over what you need."]
      .forEach(t => e.append(el("li", t)));
    groups.append(el("h2", "How it works"), e);
  }
  ORDER.forEach(s => groups.append(group(s, by[s])));
  if (focusKey) groups.querySelector(`[data-key="${focusKey}"]`)?.focus();
  footer(d);
}

function footer(d) {
  $("foot").textContent = "unsaid " + d.version + " · updated " + new Date().toLocaleTimeString();
}

// ---------------------------------------------------------------- adding

function countLinks() {
  const n = new Set($("links").value.match(/https?:\/\/[^\s<>"')\]]+/g) || []).size;
  $("found-count").textContent = n ? n + (n === 1 ? " link" : " links") + " found · Ctrl + Enter adds them" : "or press Ctrl + Enter";
}
$("links").addEventListener("input", countLinks);

$("add").addEventListener("click", async () => {
  const text = $("links").value;
  if (!text.trim()) { say("Paste at least one link first", "error"); $("links").focus(); return; }
  try {
    const d = await call("/api/links", {method: "POST", headers: {"Content-Type": "application/json"},
                                        body: JSON.stringify({text})});
    say(d.new + " added" + (d.already_queued ? ", " + d.already_queued + " already in the queue" : ""));
    $("links").value = ""; countLinks(); refresh();
  } catch (e) { say(e.message, "error"); }
});
$("links").addEventListener("keydown", e => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $("add").click(); }
});
$("choose").addEventListener("keydown", e => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("files").click(); }
});

let picked = [];
function pick(list) {
  picked = Array.from(list);
  const images = picked.filter(f => f.type.startsWith("image/")).length;
  $("picked").textContent = picked.map(f => f.name).slice(0, 3).join(", ") + (picked.length > 3 ? " …" : "");
  $("upload").hidden = !picked.length;
  $("upload").textContent = picked.length === 1 ? "Upload 1 file" : "Upload " + picked.length + " files";
  $("slides-label").hidden = images < 2;
}
$("files").addEventListener("change", e => pick(e.target.files));
["dragenter", "dragover"].forEach(t => document.addEventListener(t, e => {
  e.preventDefault(); $("drop").classList.add("over");
}));
["dragleave", "drop"].forEach(t => document.addEventListener(t, e => {
  e.preventDefault(); if (t === "drop" || !e.relatedTarget) $("drop").classList.remove("over");
}));
document.addEventListener("drop", e => { if (e.dataTransfer.files.length) pick(e.dataTransfer.files); });

$("upload").addEventListener("click", async () => {
  if (!picked.length) return;
  const fd = new FormData();
  picked.forEach(f => fd.append("files", f));
  $("upload").disabled = true; say("Uploading …");
  try {
    const d = await call("/api/files?as_slides=" + $("slides").checked, {method: "POST", body: fd});
    say(d.new + " added to the queue"); $("files").value = ""; pick([]); refresh();
  } catch (e) { say(e.message, "error"); }
  $("upload").disabled = false;
});

$("retry").addEventListener("click", async () => {
  try { const d = await call("/api/retry", {method: "POST"}); say(d.reopened + " reopened"); refresh(); }
  catch (e) { say(e.message, "error"); }
});

refresh(); setInterval(refresh, 4000);
