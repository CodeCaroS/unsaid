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
  const n = shown.reduce((a, j) => a + j.finds.length, 0);
  $("total").textContent = n + (n === 1 ? " line" : " lines") + " from " + shown.length + (shown.length === 1 ? " video" : " videos")
    + " · click a line to copy it";
  if (!shown.length) list.append(el("p", jobs.length ? "Nothing matches." : "No finished results yet.", "quiet"));
  for (const j of shown) {
    const sec = el("section", undefined, "found");
    const h = el("h2"); const a = el("a", j.title); a.href = "/results/" + j.id; h.append(a);
    if (j.url && /^https?:\/\//i.test(j.url)) {
      const s = el("a", new URL(j.url).hostname.replace(/^www\./, ""), "src");
      s.href = j.url; s.target = "_blank"; s.rel = "noopener noreferrer"; h.append(s);
    }
    sec.append(h);
    const ul = el("ul");
    j.finds.forEach(f => {
      const li = el("li"), b = el("button", f.text, "find " + f.kind);
      b.type = "button"; b.title = "Click to copy";
      b.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(f.text); unsaidToast("Copied: " + f.text); }
        catch { unsaidToast("The browser did not allow copying", "error"); }
      });
      li.append(el("span", time(f.t), "t"), b); ul.append(li);
    });
    sec.append(ul); list.append(sec);
  }
}

$("q").addEventListener("input", draw);
document.querySelectorAll("input[name=kind]").forEach(r => r.addEventListener("change", draw));
$("copy").addEventListener("click", async () => {
  const text = visible().map(j => j.title + (j.url ? "\n" + j.url : "") + "\n" + j.finds.map(f => "- " + f.text).join("\n"))
    .join("\n\n");
  try { await navigator.clipboard.writeText(text); unsaidToast("Copied " + visible().length + " videos as text"); }
  catch { unsaidToast("The browser did not allow copying", "error"); }
});

fetch("/api/found").then(r => r.json()).then(d => { jobs = d.jobs; draw(); })
  .catch(e => { $("list").textContent = "No connection: " + e.message; });
