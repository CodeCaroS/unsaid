// File upload helpers. The component shows files and their state; sending them is the app's job, and
// checking them is the server's (allowlist, signature, size, own file names: see the OWASP cheat sheet).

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
export function checkFiles(files, { accept = "", maxSize = Infinity } = {}) {
  const rules = accept.split(",").map(r => r.trim().toLowerCase()).filter(Boolean);
  const typeOk = file => !rules.length || rules.some(rule => {
    if (rule.startsWith(".")) return file.name.toLowerCase().endsWith(rule);
    if (rule.endsWith("/*")) return (file.type || "").toLowerCase().startsWith(rule.slice(0, -1));
    return (file.type || "").toLowerCase() === rule;
  });
  const accepted = [], rejected = [];
  for (const file of files) {
    const reason = !typeOk(file) ? "type" : file.size > maxSize ? "size" : file.size === 0 ? "empty" : null;
    if (reason) rejected.push({ file, reason }); else accepted.push(file);
  }
  return { accepted, rejected };
}
