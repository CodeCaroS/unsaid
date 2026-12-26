// File upload helpers. The component shows files and their state; sending them is the app's job, and
// checking them is the server's (allowlist, signature, size, own file names: see the OWASP cheat sheet).

// The words for the status line under the files (a polite live region, always rendered): it changes as
// files finish or fail, so screen readers hear the outcome (WCAG 4.1.3). A failure names the file and why,
// so the person knows which one to retry (WCAG 3.3.1): "2 of 3 uploaded, 1 failed: clip.mov (File too large)".
export function uploadSummary(files = [], t = {}) {
  if (!files.length) return "";
  const count = state => files.filter(f => f.state === state).length;
  const fill = (text, values) => text.replace(/\{(\w+)\}/g, (m, k) => (k in values ? String(values[k]) : m));
  const failed = count("failed");
  const which = files.filter(f => f.state === "failed").map(f => (f.error ? `${f.name} (${f.error})` : f.name)).filter(Boolean).join(", ");
  return [fill(t.summary ?? "{done} of {total} uploaded", { done: count("done"), total: files.length }),
    failed ? fill(t.failedSummary ?? "{failed} failed", { failed }) + (which ? `: ${which}` : "") : ""].filter(Boolean).join(", ");
}

/** 12400000 -> "12.4 MB". Decimal units, like file managers on macOS and in most upload forms. */
export function formatBytes(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return "";
  const units = ["B", "kB", "MB", "GB", "TB"];
  let i = 0, n = bytes;
  while (n >= 1000 && i < units.length - 1) { n /= 1000; i++; }
  return `${i === 0 ? n : n < 10 ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}

/**
 * Sends one file with XMLHttpRequest, because fetch() reports no upload progress.
 * onProgress gets 0 to 100. signal (an AbortSignal) cancels. Resolves with the XMLHttpRequest when the
 * server answers 2xx, rejects otherwise, so one failed file never stops the others.
 */
export function uploadFile(url, file, { method = "POST", field = "file", headers = {}, onProgress, signal } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open(method, url);
    for (const [k, v] of Object.entries(headers)) xhr.setRequestHeader(k, v);
    xhr.upload.addEventListener("progress", e => { if (e.lengthComputable) onProgress?.(Math.round((e.loaded / e.total) * 100)); });
    xhr.addEventListener("load", () => (xhr.status >= 200 && xhr.status < 300 ? resolve(xhr) : reject(new Error(`Upload failed: HTTP ${xhr.status}`))));
    xhr.addEventListener("error", () => reject(new Error("Upload failed: network error")));
    xhr.addEventListener("abort", () => reject(new DOMException("Upload cancelled", "AbortError")));
    signal?.addEventListener("abort", () => xhr.abort(), { once: true });
    const body = new FormData();
    body.append(field, file);
    xhr.send(body);
  });
}

/** A local preview URL for a file. Call revoke() when the preview is gone, or the browser keeps the file. */
export function preview(file) {
  const url = URL.createObjectURL(file);
  return { url, revoke: () => URL.revokeObjectURL(url) };
}

/**
 * Stops the browser from opening a file that is dropped next to the drop zone.
 * Returns a function that removes the listeners.
 */
export function catchStrayDrops(target = window) {
  const stop = e => { if (e.dataTransfer?.types?.includes("Files")) e.preventDefault(); };
  target.addEventListener("dragover", stop);
  target.addEventListener("drop", stop);
  return () => { target.removeEventListener("dragover", stop); target.removeEventListener("drop", stop); };
}

/**
 * Sorts chosen or dropped files before sending them. accept is the input's accept string (".mp4,video/*");
 * a dropped file bypasses the input, so it is checked here too. maxSize is in bytes.
 * Returns { accepted, rejected: [{ file, reason: "type" | "size" | "empty" }] }. Show each rejected file
 * as a failed row that says why. This is for the person, not for security: the server checks again
 * (type by content, size, a new name of its own), because anything in the browser can be bypassed.
 */
// Some systems give no type for newer formats (an iPhone's .heic on Windows or Linux has type ""); then
// the name's ending decides for image/*, video/* and audio/*.
const ENDINGS = {
  "image/": ["jpg", "jpeg", "png", "gif", "webp", "avif", "heic", "heif", "svg", "bmp", "tif", "tiff"],
  "video/": ["mp4", "mov", "m4v", "webm", "mkv", "avi", "hevc"],
  "audio/": ["mp3", "m4a", "aac", "wav", "ogg", "opus", "flac"],
};
export function checkFiles(files, { accept = "", maxSize = Infinity } = {}) {
  const rules = accept.split(",").map(r => r.trim().toLowerCase()).filter(Boolean);
  const typeOk = file => !rules.length || rules.some(rule => {
    if (rule.startsWith(".")) return file.name.toLowerCase().endsWith(rule);
    if (rule.endsWith("/*") && !file.type) return (ENDINGS[rule.slice(0, -1)] ?? []).includes(file.name.toLowerCase().split(".").pop());
    if (rule.endsWith("/*")) return file.type.toLowerCase().startsWith(rule.slice(0, -1));
    return (file.type || "").toLowerCase() === rule;
  });
  const accepted = [], rejected = [];
  for (const file of files) {
    const reason = !typeOk(file) ? "type" : file.size > maxSize ? "size" : file.size === 0 ? "empty" : null;
    if (reason) rejected.push({ file, reason }); else accepted.push(file);
  }
  return { accepted, rejected };
}
