"use strict";
// The favorites page: import the TikTok data archive, search and filter the saved posts, export them,
// and hand selected ones to the queue. Markup: joinery's StatTile, FileUpload, FilterBar, ListRow,
// StatusTag, Checkbox, LoadMore, StatusMessage and EmptyState.
(() => {
const {el, button, call} = unsaid;
const $ = id => document.getElementById(id);
const PAGE = 100;
const QUEUEABLE = new Set(["new", "failed"]);
const TAG = {new: ["Saved", ""], queued: ["In the queue", "running"], processed: ["Processed", "ok"], failed: ["Failed", "failed"]};
const KIND = {video: "Video", photo: "Photo post"};
let items = [], shown = PAGE, busy = false, asked = 0;
const picked = new Set();

function say(t, kind = "ok") {
  const m = $("msg");
  m.replaceChildren();
  if (t) {
    const p = el("p", undefined, "jn-message jn-message--" + kind);
    const icon = el("span", undefined, "jn-message__icon jn-glyph jn-glyph--" + (kind === "ok" ? "check" : "alert")); icon.setAttribute("aria-hidden", "true");
    p.append(icon, el("span", t, "jn-message__text"));
    m.append(p);
  }
}

const safeLink = url => /^https:\/\/(www\.|vm\.|vt\.)?tiktok\.com\//i.test(url) ? url : null;
const plural = (n, one, many) => n.toLocaleString() + " " + (n === 1 ? one : many);
const day = s => (s || "").slice(0, 10);

function filters() {
  const p = new URLSearchParams();
  if ($("q").value.trim()) p.set("text", $("q").value.trim());
  if ($("status").value) p.set("status", $("status").value);
  return p;
}

function removeButton(f, name) {
  const box = el("span", undefined, "confirm");
  const ask = button("Remove", "jn-button--quiet jn-button--small", {"aria-label": "Remove " + name + " from the favorites"});
  ask.addEventListener("click", () => {
    const yes = button("Yes, remove", "jn-button--danger jn-button--small");
    const no = button("Keep", "jn-button--quiet jn-button--small");
    yes.addEventListener("click", async () => {
      try {
        await call("/api/favorites/" + f.id, {method: "DELETE"}); picked.delete(f.id);
        await load(true); $("list-title").focus();  // the row is gone: keep the keyboard on the list
      }
      catch (e) { say(e.message, "error"); }
    });
    no.addEventListener("click", () => { box.replaceChildren(ask); ask.focus(); });
    box.replaceChildren(el("span", "Remove?", "confirm-q"), yes, no);
    yes.focus();
  });
  box.append(ask);
  return box;
}

function row(f) {
  const li = el("li", undefined, "jn-row fav-row");
  const name = f.caption || (f.creator ? "@" + f.creator : "") || (f.external_id ? "Post " + f.external_id : f.url);
  const pick = el("label", undefined, "fav-pick");
  const box = el("input", undefined, "jn-check__input"); box.type = "checkbox";
  box.checked = picked.has(f.id); box.disabled = !QUEUEABLE.has(f.status);
  box.addEventListener("change", () => { if (box.checked) picked.add(f.id); else picked.delete(f.id); tools(); });
  const what = f.status === "failed" ? "Select to try again: " : QUEUEABLE.has(f.status) ? "Select " : "Already queued: ";
  pick.append(box, el("span", what + name, "jn-sr"));
  li.append(pick);
  const body = el("div", undefined, "jn-row__body");
  const title = el("p", undefined, "jn-row__title");
  const url = safeLink(f.url);
  if (f.status === "processed" && f.job) {
    const a = el("a", name, "jn-row__link"); a.href = "/results/" + f.job; title.append(a);
  } else if (url) {
    const a = el("a", name, "jn-row__link"); a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; title.append(a);
  } else title.textContent = name;
  body.append(title);
  const [word, tone] = TAG[f.status];
  const src = el("p", undefined, "jn-row__source");
  src.append(el("span", word, "jn-status" + (tone ? " jn-status--" + tone : "")));
  const bits = [f.creator && f.caption ? "@" + f.creator : "", KIND[f.post_type] || "",
                f.favorited_at ? "saved " + day(f.favorited_at) : "", f.latest ? "new in the last import" : ""].filter(Boolean);
  if (bits.length) src.append(" " + bits.join(" · "));
  body.append(src);
  li.append(body);
  const acts = el("div", undefined, "jn-row__actions");
  if (f.status === "processed" && url) {
    const a = el("a", "Open on TikTok", "jn-button jn-button--quiet jn-button--small");
    a.href = url; a.target = "_blank"; a.rel = "noopener noreferrer"; a.setAttribute("aria-label", "Open on TikTok: " + name);
    acts.append(a);
  }
  acts.append(removeButton(f, name));
  li.append(acts);
  return li;
}

function tools() {
  const n = picked.size;
  $("process").disabled = !n || busy;
  $("process").querySelector(".jn-button__label").textContent = n ? "Process " + plural(n, "selected post", "selected posts") : "Process selected";
  const open = items.filter(f => QUEUEABLE.has(f.status));
  $("pick-all").checked = open.length > 0 && open.every(f => picked.has(f.id));
  $("pick-all").disabled = !open.length;
  const q = filters().toString();
  for (const fmt of ["txt", "csv", "json"]) $("ex-" + fmt).href = "/api/favorites/export." + fmt + (q ? "?" + q : "");
}

function draw() {
  const list = $("list");
  list.replaceChildren(...items.slice(0, shown).map(row));
  const more = items.length > shown;
  $("more-box").hidden = !more;
  if (more) $("more-status").textContent = items.slice(0, shown).length + " of " + items.length + " shown";
  $("shown").textContent = items.length ? String(items.length) : "";
  const empty = $("empty");
  empty.replaceChildren();
  if (!items.length) {
    const box = el("div", undefined, "jn-empty");
    const filtered = filters().toString();
    box.append(el("p", filtered ? "Nothing matches" : "No favorites yet", "jn-empty__title"),
               el("p", filtered ? "Change the search or show all." : "Import your TikTok data archive above. Nothing is downloaded until you pick posts to process.", "jn-empty__text"));
    empty.append(box);
  }
  tools();
}

async function load(keepPage = false) {
  try {
    const mine = ++asked;
    const d = await call("/api/favorites?" + filters().toString());
    if (mine !== asked) return;  // a newer search answered first or is on its way
    items = d.items;
    if (!keepPage) shown = PAGE;
    for (const k of ["total", "latest", "new", "processed"]) $("n-" + k).textContent = d.counts[k].toLocaleString();
    const keep = new Set(items.filter(f => QUEUEABLE.has(f.status)).map(f => f.id));
    for (const id of [...picked]) if (!keep.has(id)) picked.delete(id);
    const last = d.imports[0];
    $("last-import").textContent = last ? "Last import " + last.imported_at.replace("T", " ").slice(0, 16) + ": " +
      plural(last.added, "new", "new") + ", " + plural(last.duplicates, "already saved", "already saved") +
      (last.skipped ? ", " + plural(last.skipped, "link skipped (not a TikTok post)", "links skipped (not TikTok posts)") : "") : "";
    $("result").textContent = filters().toString() ? plural(items.length, "post", "posts") + " match" : "";
    draw();
  } catch (e) { say(e.message, "error"); }
}

$("archive").addEventListener("change", async () => {
  const file = $("archive").files[0];
  if (!file) return;
  const fd = new FormData(); fd.append("file", file);
  say("Reading " + file.name + " …");
  try {
    const r = await call("/api/favorites/import", {method: "POST", body: fd});
    say("Imported: " + plural(r.added, "new favorite", "new favorites") + ", " + r.duplicates.toLocaleString() + " already saved" +
        (r.skipped ? ", " + r.skipped.toLocaleString() + " skipped" : "") + ".");
    load();
  } catch (e) { say(e.message, "error"); }
  $("archive").value = "";
});

$("process").addEventListener("click", async () => {
  if (!picked.size) return;
  busy = true; tools();
  try {
    const ids = [...picked], r = {new: 0, already_queued: 0};
    for (let i = 0; i < ids.length; i += 1000) {  // in batches, so thousands of favorites go through
      const part = await call("/api/favorites/queue", {method: "POST", headers: {"Content-Type": "application/json"},
                                                       body: JSON.stringify({ids: ids.slice(i, i + 1000)})});
      r.new += part.new; r.already_queued += part.already_queued;
      ids.slice(i, i + 1000).forEach(id => picked.delete(id));
    }
    say(plural(r.new, "post", "posts") + " added to the queue." + (r.already_queued ? " " + r.already_queued + " were already there." : ""));
    load(true);
  } catch (e) { say(e.message, "error"); }
  busy = false; tools();
});

$("pick-all").addEventListener("change", () => {
  for (const f of items) if (QUEUEABLE.has(f.status)) { if ($("pick-all").checked) picked.add(f.id); else picked.delete(f.id); }
  draw();
});
$("more").addEventListener("click", () => { shown += PAGE; draw(); });
let timer;
$("q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => load(), 250); });
$("status").addEventListener("change", () => load());
load();
})();
