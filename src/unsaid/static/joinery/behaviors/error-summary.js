// Error summary: shown after a failed submit, at the top of main. It takes focus when it appears, so
// keyboard and screen reader users start at the list of problems. A link moves focus to its field and
// scrolls the question into view: the group's legend when legend and field fit in half the window
// together (as GOV.UK does), otherwise the field's label.
export function createErrorSummary(el, { focus = true } = {}) {
  if (focus) el.focus();
  const click = event => {
    const link = event.target.closest?.("a[href^='#']");
    if (!link || !el.contains(link)) return;
    const field = document.getElementById(link.getAttribute("href").slice(1));
    if (!field) return;
    event.preventDefault();
    field.focus({ preventScroll: true });
    questionOf(field).scrollIntoView?.({ block: "start" });
  };
  el.addEventListener("click", click);
  return { destroy: () => el.removeEventListener("click", click) };
}

function questionOf(field) {
  const legend = field.closest("fieldset")?.querySelector("legend");
  if (legend) {
    const top = legend.getBoundingClientRect().top, bottom = field.getBoundingClientRect().bottom;
    if (bottom - top < window.innerHeight / 2) return legend;
  }
  return (field.id && document.querySelector(`label[for="${CSS.escape(field.id)}"]`)) || field;
}

// The href of a field's link: its id as written, like the Jinja macro, so server and client agree.
export const fieldHref = field => `#${field}`;
