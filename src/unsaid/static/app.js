"use strict";
const NAMES = {running: "Running", failed: "Failed", pending: "Waiting", done: "Done", duplicate: "Duplicates"};
const ORDER = ["running", "failed", "pending", "done", "duplicate"];
const SHOWN = 8;  // finds shown per row before "+ n more"
const $ = id => document.getElementById(id);
const say = t => { $("msg").textContent = t; };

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
  j.finds.slice(0, SHOWN).forEach(f => p.append(el("mark", f.text, f.kind)));
  if (j.finds.length > SHOWN) {
    const more = el("a", "+ " + (j.finds.length - SHOWN) + " more"); more.href = "/results/" + j.id; p.append(more);
  }
  return p;
}

function row(j) {
  const li = el("li", undefined, j.state);
  const body = el("div", undefined, "body");
  const url = safeLink(j.input);
  const head = el("div", undefined, "head");
  if (j.state === "running") head.append(el("span", undefined, "dot"));
  const name = j.has_result && j.state === "done" ? el("a", j.title || j.input) : el("span", j.title || j.input);
  if (j.has_result && j.state === "done") name.href = "/results/" + j.id;
  head.append(name);
  if (url && j.title) {
    const src = el("a", new URL(url).hostname.replace(/^www\./, ""), "src");
    src.href = url; src.target = "_blank"; src.rel = "noopener noreferrer"; head.append(src);
  }
  body.append(head);
  if (j.state === "done") body.append(finds(j));
  if (j.error && j.state !== "done") body.append(el("div", j.error + " (attempt " + j.attempts + ")", "err"));
  li.append(body);
  if (j.state !== "running") {
    const x = el("button", "×", "x"); x.title = "Remove from the queue"; x.setAttribute("aria-label", "Remove #" + j.id);
    x.addEventListener("click", async () => {
      try { await call("/api/jobs/" + j.id, {method: "DELETE"}); refresh(); } catch (e) { say(e.message); }
    });
    li.append(x);
  }
  return li;
}

async function refresh() {
  let d;
  try { d = await call("/api/status"); } catch (e) { say("No connection: " + e.message); return; }
  const c = d.counts;
  const parts = ORDER.filter(s => c[s]).map(s => c[s] + " " + NAMES[s].toLowerCase());
  $("counts").textContent = parts.length ? parts.join(" · ") : "Nothing in the queue yet.";
  $("retry").hidden = !c.failed;
  const groups = $("groups"); groups.replaceChildren();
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
    say(d.new + " added, " + d.already_queued + " already in the queue"); $("links").value = ""; refresh();
  } catch (e) { say(e.message); }
});

let picked = [];
function pick(list) {
  picked = Array.from(list);
  const images = picked.filter(f => f.type.startsWith("image/")).length;
  $("picked").textContent = picked.length ? picked.length + " file(s): " + picked.map(f => f.name).slice(0, 3).join(", ")
    + (picked.length > 3 ? " …" : "") : "";
  $("upload").hidden = !picked.length;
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
  } catch (e) { say(e.message); }
  $("upload").disabled = false;
});

$("retry").addEventListener("click", async () => {
  try { const d = await call("/api/retry", {method: "POST"}); say(d.reopened + " reopened"); refresh(); }
  catch (e) { say(e.message); }
});

refresh(); setInterval(refresh, 4000);
