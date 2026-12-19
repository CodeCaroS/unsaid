"use strict";
const $ = id => document.getElementById(id);
let jobs = [];

function el(tag, text, cls) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (cls) e.className = cls;
  return e;
}
const time = t => t == null ? "" : Math.floor(t / 60) + ":" + String(Math.floor(t % 60)).padStart(2, "0");

function visible() {
  const q = $("q").value.trim().toLowerCase();
  const kind = document.querySelector("input[name=kind]:checked").value;
  return jobs.map(j => ({...j, finds: j.finds.filter(f =>
    (!kind || f.kind === kind) && (!q || f.text.toLowerCase().includes(q)))})).filter(j => j.finds.length);
}

function draw() {
  const list = $("list"); list.replaceChildren();
  const shown = visible();
  if (!shown.length) list.append(el("p", jobs.length ? "Nothing matches." : "No finished results yet.", "quiet"));
  for (const j of shown) {
    const sec = el("section", undefined, "found");
    const h = el("h3"); const a = el("a", j.title); a.href = "/results/" + j.id; h.append(a);
    if (j.url && /^https?:\/\//i.test(j.url)) {
      const s = el("a", new URL(j.url).hostname.replace(/^www\./, ""), "src");
      s.href = j.url; s.target = "_blank"; s.rel = "noopener noreferrer"; h.append(s);
    }
    sec.append(h);
    const ul = el("ul");
    j.finds.forEach(f => {
      const li = el("li"); li.append(el("span", time(f.t), "t"), el("mark", f.text, f.kind)); ul.append(li);
    });
    sec.append(ul); list.append(sec);
  }
}

$("q").addEventListener("input", draw);
document.querySelectorAll("input[name=kind]").forEach(r => r.addEventListener("change", draw));
$("copy").addEventListener("click", async () => {
  const text = visible().map(j => j.title + (j.url ? "\n" + j.url : "") + "\n" + j.finds.map(f => "- " + f.text).join("\n"))
    .join("\n\n");
  try { await navigator.clipboard.writeText(text); $("msg").textContent = "Copied"; }
  catch { $("msg").textContent = "The browser did not allow copying"; }
});

fetch("/api/found").then(r => r.json()).then(d => { jobs = d.jobs; draw(); })
  .catch(e => { $("list").textContent = "No connection: " + e.message; });
