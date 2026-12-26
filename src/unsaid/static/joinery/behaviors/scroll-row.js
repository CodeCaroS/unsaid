// ScrollRow: a row that scrolls sideways, with two buttons that move it by what is in view, so nobody has to
// swipe, and a count in words. Buttons and count stay hidden until the items don't fit, and
// without a script: the row is then a plain scrolling list. The count changes after the row has come to
// rest, so a screen reader hears one message per move, and it is a status only from the first press on: loading
// the page or resizing the window announces nothing.
import { fill } from "./chips.js";

export const SCROLL_ROW_REST = 150;

/** Which items are fully in view, from their edges along the row: { from, to } as indexes. */
export function itemsInView(items, view, slack = 2) {
  const inside = items.flatMap((r, i) => (r.start >= view.start - slack && r.end <= view.end + slack ? [i] : []));
  if (inside.length) return { from: inside[0], to: inside.at(-1) };
  // None fits whole (large text, a narrow window): the one that shows most.
  const shown = r => Math.min(r.end, view.end) - Math.max(r.start, view.start);
  const i = items.reduce((best, r, k) => (shown(r) > shown(items[best]) ? k : best), 0);
  return { from: i, to: i };
}

/** The item a button brings to the start: the first one after those in view, or as many back. */
export function stepTo({ from, to }, direction, count) {
  return direction > 0 ? Math.min(to + 1, count - 1) : Math.max(from - (to - from + 1), 0);
}

/** Wires a .jn-scroll-row. Returns { destroy() }. */
export function createScrollRow(root) {
  const track = root.querySelector(":scope > .jn-scroll-row__track");
  const list = track?.querySelector(":scope > .jn-scroll-row__list");
  const controls = root.querySelector(".jn-scroll-row__controls");
  const count = controls?.querySelector(".jn-scroll-row__count");
  const buttons = [...(controls?.querySelectorAll(".jn-scroll-row__step") ?? [])];
  if (!list || !controls) return { destroy() {} };
  const rtl = () => getComputedStyle(track).direction === "rtl";
  // Edges measured from the row's own start, so right to left needs no second set of rules.
  const measure = () => {
    const box = track.getBoundingClientRect(), pad = parseFloat(getComputedStyle(track).paddingInlineStart) || 0, mirrored = rtl();
    const edge = r => (mirrored ? { start: box.right - r.right, end: box.right - r.left } : { start: r.left - box.left, end: r.right - box.left });
    return { view: { start: pad, end: box.width - pad }, items: [...list.children].map(li => edge(li.getBoundingClientRect())) };
  };
  let timer, target = null;
  const mark = at => {
    const max = track.scrollWidth - track.clientWidth;
    for (const b of buttons) {
      const done = b.dataset.step === "1" ? at >= max - 1 : at <= 1;
      done ? b.setAttribute("aria-disabled", "true") : b.removeAttribute("aria-disabled");
    }
  };
  const update = () => {
    timer = undefined;
    target = null;
    const fits = track.scrollWidth - track.clientWidth <= 1;
    // A button that had the focus keeps it as long as there is something to scroll.
    if (controls.hidden !== fits) controls.hidden = fits;
    const { view, items } = measure();
    if (fits || !items.length) return;
    const { from, to } = itemsInView(items, view);
    const text = fill(from === to ? controls.dataset.one : controls.dataset.range, { from: from + 1, to: to + 1, total: items.length });
    if (count && count.textContent !== text) count.textContent = text;
    mark(Math.abs(track.scrollLeft));
  };
  const settle = () => { clearTimeout(timer); timer = setTimeout(update, SCROLL_ROW_REST); };
  const step = event => {
    const button = event.target.closest(".jn-scroll-row__step");
    if (!button || button.getAttribute("aria-disabled") === "true") return;
    const { view, items } = measure();
    if (!items.length) return;
    // A second press while the row still moves goes on from where the first one is heading.
    const now = itemsInView(items, view), size = now.to - now.from;
    const index = stepTo(target === null ? now : { from: target, to: target + size }, Number(button.dataset.step), items.length);
    target = index;
    const delta = items[index].start - view.start;
    count?.setAttribute("role", "status");
    // The buttons say at once what works where the row is heading, so going back needs no waiting.
    mark(Math.abs(track.scrollLeft) + delta);
    // Under reduced motion the row jumps.
    track.scrollTo({ left: track.scrollLeft + (rtl() ? -delta : delta), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
    settle();
  };
  // Tabbing into a card that is cut off at the edge brings all of it in, with its ring: the browser only
  // looks at the link, which can be in view while its card is not. A press never moves the row under the pointer.
  const reveal = event => {
    if (!event.target.matches(":focus-visible")) return;
    const { view, items } = measure(), item = items[[...list.children].findIndex(li => li.contains(event.target))];
    if (!item || (item.start >= view.start - 1 && item.end <= view.end + 1)) return;
    const delta = item.start - view.start;
    track.scrollTo({ left: track.scrollLeft + (rtl() ? -delta : delta), behavior: "instant" });
  };
  controls.addEventListener("click", step);
  list.addEventListener("focusin", reveal);
  track.addEventListener("scroll", settle, { passive: true });
  // The window, the text size and the number of items change what fits.
  const sizes = new ResizeObserver(settle);
  sizes.observe(track);
  sizes.observe(list);
  const children = new MutationObserver(settle);
  children.observe(list, { childList: true });
  update();
  return {
    destroy() {
      clearTimeout(timer); sizes.disconnect(); children.disconnect();
      controls.removeEventListener("click", step); list.removeEventListener("focusin", reveal); track.removeEventListener("scroll", settle);
    },
  };
}
