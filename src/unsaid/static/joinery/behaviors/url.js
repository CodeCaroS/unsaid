// Links from data. safeHref(href) returns the href when it is relative or uses a scheme that only navigates
// (http, https, mailto, tel), and undefined otherwise, so javascript:, data: and vbscript: URLs never reach an
// <a>. Browsers ignore control characters and spaces inside a scheme ("java\tscript:"), so they are removed first.
export const SAFE_SCHEMES = ["http", "https", "mailto", "tel"];

export function safeHref(href) {
  if (href === undefined || href === null) return undefined;
  const text = String(href);
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(text.replace(/[\u0000-\u0020\u007f-\u009f]/g, ""));
  if (!scheme) return text;
  return SAFE_SCHEMES.includes(scheme[1].toLowerCase()) ? text : undefined;
}
