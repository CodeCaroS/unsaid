// Says something to screen readers from a control that has no status line of its own (HoldButton).
// A live region must exist before it speaks, so the control calls createAnnouncer(el) when it is mounted and
// say(text) later. All controls share one hidden region per page, or per modal dialog: outside an open
// dialog the page is inert and its live regions are silent.
const regions = new WeakMap();

function regionFor(el) {
  const root = el.closest("dialog") ?? el.ownerDocument.body;
  let region = regions.get(root);
  if (!region?.isConnected) {
    region = el.ownerDocument.createElement("div");
    region.className = "jn-sr";
    region.setAttribute("role", "status");
    region.dataset.announcer = "";
    root.append(region);
    regions.set(root, region);
  }
  return region;
}

export function createAnnouncer(el) {
  if (el) regionFor(el);
  return text => { if (el?.isConnected) regionFor(el).textContent = text; };
}
