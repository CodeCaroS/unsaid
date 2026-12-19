"use strict";
const NAMES = {running: "Running", failed: "Failed", pending: "Waiting", done: "Done", duplicate: "Duplicates"};
const ORDER = ["running", "failed", "pending", "done", "duplicate"];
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

function row(j) {
  const li = el("li");
  li.append(el("span", "#" + j.id, "id"));
  const body = el("div", undefined, "body");
  const url = safeLink(j.input);
  const head = url ? el("a", j.input) : el("span", j.input);
  if (url) { head.href = url; head.target = "_blank"; head.rel = "noopener noreferrer"; }
  if (j.state === "running") body.append(el("span", undefined, "dot"));
  body.append(head);
  if (j.title) body.append(el("div", j.title, "quiet"));
  if (j.error && j.state !== "done") body.append(el("div", j.error + " (attempt " + j.attempts + ")", "err"));
  li.append(body);
  if (j.has_result && j.state === "done") {
    const a = el("a", "Open result"); a.href = "/results/" + j.id; li.append(a);
  }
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
  const c = d.counts, total = Object.values(c).reduce((a, b) => a + b, 0);
  const counts = $("counts"); counts.replaceChildren();
  for (const [k, n] of [["total", total], ...ORDER.map(s => [s, c[s]])]) {
    const s = el("span", k === "total" ? "Total" : NAMES[k]); s.prepend(el("b", String(n))); counts.append(s);
  }
  $("retry").disabled = !c.failed;
  const groups = $("groups"); groups.replaceChildren();
  if (!total) {
    const e = el("div", "The queue is empty. Paste a few links above to get started.", "card quiet empty");
    groups.append(e);
  }
  for (const state of ORDER) {
    let items = d.jobs.filter(j => j.state === state);
    if (!items.length) continue;
    if (state === "done") items = items.reverse();
    groups.append(el("h2", NAMES[state] + " · " + items.length));
    const card = el("div", undefined, "card"), ul = el("ul", undefined, "jobs");
    items.forEach(j => ul.append(row(j)));
    card.append(ul); groups.append(card);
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
  $("picked").textContent = picked.length ? picked.length + " file(s): " + picked.map(f => f.name).slice(0, 3).join(", ")
    + (picked.length > 3 ? " …" : "") : "nothing selected";
  $("upload").disabled = !picked.length;
}
$("files").addEventListener("change", e => pick(e.target.files));
const drop = $("drop");
["dragenter", "dragover"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => pick(e.dataTransfer.files));

$("upload").addEventListener("click", async () => {
  if (!picked.length) return;
  const fd = new FormData();
  picked.forEach(f => fd.append("files", f));
  $("upload").disabled = true; say("Uploading …");
  try {
    const d = await call("/api/files?as_slides=" + $("slides").checked, {method: "POST", body: fd});
    say(d.new + " added to the queue"); $("files").value = ""; pick([]); refresh();
  } catch (e) { say(e.message); $("upload").disabled = false; }
});

$("retry").addEventListener("click", async () => {
  try { const d = await call("/api/retry", {method: "POST"}); say(d.reopened + " reopened"); refresh(); }
  catch (e) { say(e.message); }
});

refresh(); setInterval(refresh, 4000);
