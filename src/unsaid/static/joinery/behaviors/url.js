// Links from data. safeHref(href) returns the href when it is relative or uses a scheme that only navigates
// (http, https, mailto, tel), and undefined otherwise, so javascript:, data: and vbscript: URLs never reach an
// <a>. Browsers trim control characters and spaces at the ends and drop tabs and newlines anywhere
// ("java\tscript:" runs). safeHref removes all of them wherever they are before it reads the scheme: stricter,
// so a rare relative link such as "my page: draft" is dropped rather than risk one.
export const SAFE_SCHEMES = ["http", "https", "mailto", "tel"];

export function safeHref(href) {
  if (href === undefined || href === null) return undefined;
  const text = String(href);
  const scheme = /^([a-z][a-z0-9+.-]*):/i.exec(text.replace(/[\u0000-\u0020\u007f-\u009f]/g, ""));
  if (!scheme) return text;
  return SAFE_SCHEMES.includes(scheme[1].toLowerCase()) ? text : undefined;
}

/** True for a link to another page of the app itself: no scheme, no other host, not just a place on this page. */
export const isAppLink = href => typeof href === "string" && !/^([a-z][a-z0-9+.-]*:|[/\\]{2}|#)/i.test(href.replace(/[\u0000-\u0020\u007f-\u009f]/g, ""));
