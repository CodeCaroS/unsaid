"use strict";
// The queue part of the start page: adding links and files, and what is not finished yet.
// Finished videos are cards in the library below (library.js). Markup: joinery's ListGroup, ListRow,
// StatusTag, ListSummary, ProgressLine, StatusMessage, FileUpload and EmptyState.
(() => {
const {el, button, label, call, upload, setRead} = unsaid;
const NAMES = {running: "Running", failed: "Failed", pending: "Waiting", duplicate: "Duplicates"};
const TAG = {running: ["Reading", "running"], failed: ["Failed", "failed"], pending: ["Waiting", ""],
             duplicate: ["Duplicate", ""]};
const ORDER = ["running", "failed", "pending", "duplicate"];
const FOLD = {pending: 3, duplicate: 0};  // rows shown before "Show all": a long queue folds, so the library stays in view
let lastDone = null, lastDrawn = "";
const open = new Set();        // groups the user unfolded; kept across refreshes
const $ = id => document.getElementById(id);

function say(t, kind = "ok") {
  const m = $("msg");
  m.replaceChildren();
  if (t) {
    const p = el("p", undefined, "jn-message jn-message--" + kind);
    const icon = el("span", undefined, "jn-message__icon jn-glyph jn-glyph--" + (kind === "ok" ? "check" : "alert")); icon.setAttribute("aria-hidden", "true");
    p.append(icon, el("span", t, "jn-message__text"));
    m.append(p);
  }
  clearTimeout(say.timer); if (kind === "ok" && t) say.timer = setTimeout(() => say(""), 6000);
}

const safeLink = url => /^https?:\/\//i.test(url) ? url : null;
const host = url => new URL(url).hostname.replace(/^www\./, "");

function duration(s) {
  if (s < 90) return "less than 2 minutes left";
  const m = Math.round(s / 60);
  if (m < 90) return "about " + m + " min left";
  const h = Math.floor(m / 60), r = m % 60;
  return "about " + h + " h" + (r ? " " + r + " min" : "") + " left";
}

// What to do about the errors people actually run into, in plain words
const HINTS = [
  [/^Refused: livestreams/i, "A livestream has no end. Once the recording is online, add its link."],
  [/^Refused/i, "unsaid refuses this link on purpose (see the README, section Security)."],
  [/^No network/i, "There is no network right now. The links wait and go on by themselves."],
  [/cannot resolve/i, "This site was not found. Check the address for typos."],
  [/private|login|log in|sign in|not available|removed|deleted|404/i, "The video is private, deleted or not reachable without logging in."],
  [/^Speech not read/i, "The speech model could not be loaded or ran out of memory. unsaid tries again by itself."],
  [/unsupported|no supported video|extractor/i, "The site changed or is not supported. Updating yt-dlp often helps (see Troubleshooting in the README)."],
  [/memory|killed|MemoryError/i, "The worker ran out of memory. Give Docker more memory or use a smaller model."],
  [/timed? ?out|timeout|connection/i, "The connection failed. Retry later."],
];
const hint = err => (HINTS.find(([re]) => re.test(err)) || [null, ""])[1];

function removeButton(j) {
  // Removing also deletes the upload, so it asks once, inline, without a dialog
  const box = el("span", undefined, "confirm");
  const ask = button("Remove", "jn-button--quiet jn-button--small",
                     {"aria-label": "Remove " + (j.title || "#" + j.id) + " from the queue", "data-key": "remove-" + j.id});
  ask.addEventListener("click", () => {
    const yes = button("Yes, remove", "jn-button--danger jn-button--small", {"data-confirm": ""});
    const no = button("Keep", "jn-button--quiet jn-button--small");
    yes.addEventListener("click", async () => {
      try { await call("/api/jobs/" + j.id, {method: "DELETE"}); }
      catch (e) { say(e.message, "error"); return; }
      // Close the question first: refresh() never redraws under an open one, so the row would stay forever
      setRead(j.id, false);
      const li = box.closest("li"), next = li?.nextElementSibling || li?.previousElementSibling;
      li?.remove();
      say("Removed " + (j.title || "#" + j.id));
      lastDrawn = null; await refresh();
      // Keep the keyboard in the list: the neighbour's Remove button, or the links field when it was the last one
      const key = next?.querySelector("[data-key]")?.dataset.key;
      const target = (key && $("groups").querySelector(`[data-key="${key}"]`)) || $("links");
      target?.focus();
    });
    no.addEventListener("click", () => { box.replaceChildren(ask); ask.focus(); });
    box.replaceChildren(el("span", "Remove?", "confirm-q"), yes, no);
    yes.focus();
  });
  box.append(ask);
  return box;
}

// A finished video that waits to be read again: nothing gets lost, so nothing is asked
function cancelButton(j) {
  const b = button("Cancel", "jn-button--quiet jn-button--small",
                   {"aria-label": "Do not read " + (j.title || "#" + j.id) + " again", "data-key": "remove-" + j.id});
  b.addEventListener("click", async () => {
    try { await call("/api/jobs/" + j.id, {method: "DELETE"}); } catch (e) { say(e.message, "error"); return; }
    say("Back in the library"); await refresh(); $("links").focus();
  });
  return b;
}

function row(j) {
  const li = el("li", undefined, "jn-row");
  const [word, tone] = TAG[j.state];
  li.append(el("span", word, "jn-status jn-row__state" + (tone ? " jn-status--" + tone : "")));
  const body = el("div", undefined, "jn-row__body");
  const url = safeLink(j.input);
  const title = el("p", undefined, "jn-row__title");
  if (url) {
    const a = el("a", j.title || j.input, "jn-row__link"); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer";
    title.append(a);
  } else title.textContent = j.title || j.input;
  body.append(title);
  const source = j.state === "running" ? "downloading and reading, this takes about as long as the video"
    : j.again ? "waits to be read again; its result is back once that is done"
    : j.state === "duplicate" ? "same video as another link in the queue" : url && j.title ? host(url) : "";
  if (source) body.append(el("p", source, "jn-row__source"));
  if (j.state === "running") {
    const bar = el("div", undefined, "jn-progress jn-row__progress");
    bar.setAttribute("role", "progressbar"); bar.setAttribute("aria-label", "Reading " + (j.title || "#" + j.id));
    bar.append(el("span", undefined, "jn-progress__fill"));
    body.append(bar);
  }
  if (j.error && j.state !== "done") {
    body.append(el("p", j.error + (j.attempts ? " (attempt " + j.attempts + ")" : ""), "jn-row__error"));
    if (hint(j.error)) body.append(el("p", hint(j.error), "jn-row__hint"));
  }
  li.append(body);
  const acts = el("div", undefined, "jn-row__actions");
  if (j.state !== "running") acts.append(j.again ? cancelButton(j) : removeButton(j));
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
  $("eta").textContent = d.eta ? duration(d.eta) : ""; $("eta").hidden = !d.eta;
  const bar = $("bar"), pct = Math.round(100 * c.done / Math.max(1, work));
  bar.hidden = !(c.pending || c.running);
  if (bar.joinery) bar.joinery.set("value", pct); else bar.setAttribute("aria-valuenow", String(pct));
  $("retry").hidden = !c.failed;
}

function group(state, items) {
  if (!items.length) return document.createDocumentFragment();
  const box = el("section", undefined, "jn-group");
  const id = "group-" + state;
  box.setAttribute("aria-labelledby", id);
  const head = el("h2", NAMES[state] + " ", "jn-group__title"); head.id = id;
  head.append(el("span", String(items.length), "jn-group__count"));
  box.append(head);
  const limit = open.has(state) ? Infinity : FOLD[state] ?? Infinity;
  const toggle = (text, on) => {
    const b = button(text, "jn-button--quiet jn-button--small jn-group__more", {"data-key": "more-" + state});
    b.addEventListener("click", () => { if (on) open.add(state); else open.delete(state); refresh(); });
    return b;
  };
  if (limit > 0) {
    const ul = el("ul", undefined, "jn-group__list");
    items.slice(0, limit).forEach(j => ul.append(row(j)));
    box.append(ul);
  }
  if (items.length > limit) box.append(toggle(limit ? "Show all " + items.length : "Show them", true));
  else if (open.has(state) && FOLD[state] !== undefined) box.append(toggle("Show fewer", false));
  return box;
}

function howItWorks() {
  const box = el("div", undefined, "jn-empty");
  box.append(el("p", "How it works", "jn-empty__title"));
  ["Paste one or more links above, or drop files on this page.",
   "unsaid downloads each video and reads the speech and the text on screen.",
   "Every finished video becomes a card in the library below. What was shown but never said is marked; " +
   "click a marked line to copy it, and mark a video as read once you have taken over what you need."]
    .forEach(t => box.append(el("p", t, "jn-empty__text")));
  return box;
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
  const drawn = JSON.stringify([d.jobs, d.counts.done > 0, [...open]]);
  if (drawn === lastDrawn || groups.querySelector("[data-confirm]")) return footer(d);
  lastDrawn = drawn;
  const focusKey = document.activeElement?.dataset?.key;
  groups.replaceChildren();
  if (!d.jobs.length && !d.counts.done) groups.append(howItWorks());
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
  $("found-count").textContent = n ? n + (n === 1 ? " link" : " links") + " found, Ctrl + Enter adds them." : "Ctrl + Enter adds them.";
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

let picked = [];
function pick(list) {
  picked = Array.from(list);
  const images = picked.filter(f => f.type.startsWith("image/")).length;
  const names = picked.map(f => f.name);
  $("picked").textContent = (picked.length === 1 ? "1 file: " : picked.length + " files: ") +
    names.slice(0, 3).join(", ") + (names.length > 3 ? " …" : "");
  $("picked-box").hidden = !picked.length;
  label($("upload"), picked.length === 1 ? "Upload 1 file" : "Upload " + picked.length + " files");
  $("slides-box").hidden = images < 2;
}
// joinery's FileUpload hands over the files picked or dropped on its zone; a drop anywhere else counts too
$("drop").addEventListener("joinery:add", e => pick(e.detail));
const zone = () => $("drop").querySelector(".jn-upload__zone");
["dragenter", "dragover"].forEach(t => document.addEventListener(t, e => {
  if (!e.dataTransfer?.types?.includes("Files")) return;
  e.preventDefault(); zone().dataset.dragging = "";
}));
document.addEventListener("dragleave", e => { if (!e.relatedTarget) delete zone().dataset.dragging; });
document.addEventListener("drop", e => {
  e.preventDefault(); delete zone().dataset.dragging;
  if (!zone().contains(e.target) && e.dataTransfer.files.length) pick(e.dataTransfer.files);
});
$("unpick").addEventListener("click", () => { pick([]); zone().querySelector("input").focus(); });

$("upload").addEventListener("click", async () => {
  if (!picked.length) return;
  const fd = new FormData();
  picked.forEach(f => fd.append("files", f));
  const up = $("upload");
  const bar = $("upload-bar"), text = $("upload-status");
  up.joinery?.set("loading", true); say("Uploading …");  // announced once; the percentage below is not
  bar.hidden = text.hidden = false;
  const progress = pct => {
    if (bar.joinery) bar.joinery.set("value", pct); else bar.setAttribute("aria-valuenow", String(pct));
    text.textContent = pct < 100 ? pct + " % uploaded" : "Uploaded, saving …";
  };
  progress(0);  // not where the last upload ended
  try {
    const d = await upload("/api/files?as_slides=" + $("slides").checked, fd, progress);
    say(d.new + " added to the queue"); pick([]); refresh();
  } catch (e) { say(e.message, "error"); }
  bar.hidden = text.hidden = true; text.textContent = "";
  up.joinery?.set("loading", false);
});

$("retry").addEventListener("click", async () => {
  try { const d = await call("/api/retry", {method: "POST"}); say(d.reopened + " reopened"); refresh(); }
  catch (e) { say(e.message, "error"); }
});

document.addEventListener("unsaid:queued", () => refresh());  // sent by library.js: "Read again"
refresh();
// Nobody looks at a tab in the background: ask again once it is back
setInterval(() => { if (!document.hidden) refresh(); }, 4000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
})();
