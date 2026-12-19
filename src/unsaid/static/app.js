"use strict";
const NAMES = {running: "Running", failed: "Failed", pending: "Waiting", done: "Done", duplicate: "Duplicates"};
const ORDER = ["running", "failed", "pending", "done", "duplicate"];
const STATE = {running: "reading", failed: "failed", pending: "waiting", done: "done", duplicate: "duplicate"};
const SHOWN = 8;  // finds shown per row before "+ n more"
const $ = id => document.getElementById(id);
function say(t, kind = "ok") {
  const m = $("msg"); m.textContent = t; m.className = t ? kind : "";
  clearTimeout(say.timer); if (kind === "ok" && t) say.timer = setTimeout(() => say(""), 6000);
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); say("Copied: " + text); }
  catch { say("The browser did not allow copying", "error"); }
}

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

const safeLink = url => /^https?:\/\//i.test(url) ? url : null;

function finds(j) {
  // The point of a finished job: what it only showed. Shown right in the list, marked like in the result.
  const p = el("p", undefined, "finds");
  if (!j.finds.length) { p.append(el("span", "nothing only on screen", "quiet")); return p; }
  j.finds.slice(0, SHOWN).forEach(f => {
    const b = el("button", f.text, "find " + f.kind); b.title = "Click to copy"; b.type = "button";
    b.addEventListener("click", () => copy(f.text)); p.append(b);
  });
  if (j.finds.length > SHOWN) {
    const more = el("a", "all " + j.finds.length + " →"); more.href = "/results/" + j.id; p.append(more);
  }
  return p;
}

function row(j) {
  const li = el("li", undefined, j.state);
  const body = el("div", undefined, "body");
  const url = safeLink(j.input);
  const head = el("div", undefined, "head");
  head.append(el("span", STATE[j.state], "state " + j.state));
  const name = j.has_result && j.state === "done" ? el("a", j.title || j.input) : el("span", j.title || j.input);
  if (j.has_result && j.state === "done") name.href = "/results/" + j.id;
  head.append(name);
  if (url && j.title) {
    const src = el("a", new URL(url).hostname.replace(/^www\./, ""), "src");
    src.href = url; src.target = "_blank"; src.rel = "noopener noreferrer"; head.append(src);
  }
  body.append(head);
  if (j.state === "done") body.append(finds(j));
  if (j.state === "running") body.append(el("div", "downloading and reading, this takes about as long as the video", "quiet small"));
  if (j.error && j.state !== "done") body.append(el("div", j.error + " (attempt " + j.attempts + ")", "err"));
  if (j.state === "duplicate") body.append(el("div", "same video as another link in the queue", "quiet small"));
  li.append(body);
  if (j.state !== "running") {
    const x = el("button", "Remove", "x"); x.type = "button"; x.setAttribute("aria-label", "Remove #" + j.id + " from the queue");
    x.addEventListener("click", async () => {
      try { await call("/api/jobs/" + j.id, {method: "DELETE"}); refresh(); } catch (e) { say(e.message, "error"); }
    });
    li.append(x);
  }
  return li;
}

async function refresh() {
  let d;
  try { d = await call("/api/status"); } catch (e) { say("No connection to unsaid: " + e.message, "error"); return; }
  const c = d.counts;
  const parts = ORDER.filter(s => c[s]).map(s => c[s] + " " + NAMES[s].toLowerCase());
  $("counts").textContent = parts.length ? parts.join(" · ") : "Nothing in the queue yet.";
  $("retry").hidden = !c.failed;
  const groups = $("groups"); groups.replaceChildren();
  if (!d.jobs.length) {
    const e = el("ol", undefined, "empty");
    ["Paste one or more links above, or drop files on this page.",
     "unsaid downloads each video and reads the speech and the text on screen.",
     "What is shown but never said appears here, marked. Click a marked line to copy it."]
      .forEach(t => e.append(el("li", t)));
    groups.append(el("h2", "How it works"), e);
  }
  for (const state of ORDER) {
    let items = d.jobs.filter(j => j.state === state);
    if (!items.length) continue;
    if (state === "done") items = items.reverse();
    groups.append(el("h2", NAMES[state]));
    const ul = el("ul", undefined, "jobs");
    items.forEach(j => ul.append(row(j)));
    groups.append(ul);
  }
  $("foot").textContent = "unsaid " + d.version + " · updated " + new Date().toLocaleTimeString();
}

$("add").addEventListener("click", async () => {
  const text = $("links").value;
  if (!text.trim()) return;
  try {
    const d = await call("/api/links", {method: "POST", headers: {"Content-Type": "application/json"},
                                        body: JSON.stringify({text})});
    say(d.new + " added" + (d.already_queued ? ", " + d.already_queued + " already in the queue" : ""));
    $("links").value = ""; refresh();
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
