// Agent bridge (#149): lets an AI agent in the page read what it can do and do it, instead of finding
// buttons in screenshots and clicking coordinates. It is deliberately thin: snapshot() lists the controls
// a person could use right now, with their accessible name and state, and act() works them through the
// same DOM a person uses (a real click, the native value setter plus input and change events). So every
// action fires the same joinery:<name> events, validation and announcements as a person's: there is no
// silent path, and the app needs no second API.
//
//   import { createAgentBridge } from "@codecaros/joinery-core/behaviors/agent.js";
//   window.joineryAgent = createAgentBridge({ allow: "#settings", confirm: ask => confirm(ask.text) });
//
// Safety: the bridge only reaches controls inside allow (a selector, default the whole root), never
// reports what is typed into password, one-time-code, card fields or anything inside [data-agent-private],
// refuses disabled controls, and asks confirm() first for any control marked [data-agent-confirm]. It does
// not replace the server's checks: an agent's request is a user's request, checked for auth and input.

import { labelText } from "./label-text.js";

const CONTROLS = "button, a[href], input:not([type=hidden]), select, textarea, [role=switch], [role=tab], [role=option], [role=menuitem], [role=checkbox], [role=radio]";
const SECRET_AUTOCOMPLETE = /\b(current-password|new-password|one-time-code|cc-number|cc-csc|cc-exp)\b/;

// A modal dialog makes the rest of the page inert without an [inert] attribute; only its inside counts then.
const blockedByModal = el => { const modal = el.ownerDocument.querySelector("dialog:modal"); return modal != null && !modal.contains(el); };
const shown = el => (el.checkVisibility ? el.checkVisibility({ visibilityProperty: true, opacityProperty: true }) : el.getClientRects().length > 0);
const visible = el => !el.closest("[hidden], [inert], [aria-hidden=true]") && !blockedByModal(el) && shown(el);
const disabled = el => el.disabled || el.closest("fieldset:disabled") != null || el.getAttribute("aria-disabled") === "true" || el.getAttribute("aria-busy") === "true";
const secret = el => el.type === "password" || el.classList.contains("jn-password__input") || SECRET_AUTOCOMPLETE.test(el.autocomplete ?? "") || el.closest("[data-agent-private]") != null;
const text = node => (node?.textContent ?? "").replace(/\s+/g, " ").trim();
const words = node => labelText(node).replace(/\s+/g, " ").trim();

/** The accessible name, as far as a page script can tell: aria-labelledby, aria-label, label, alt, text. */
export function nameOf(el) {
  const ids = el.getAttribute("aria-labelledby");
  if (ids) return ids.split(/\s+/).map(id => words(el.ownerDocument.getElementById(id))).filter(Boolean).join(" ");
  if (el.getAttribute("aria-label")) return el.getAttribute("aria-label").trim();
  // A label that wraps its control would otherwise also read the control's own text (a select's options).
  if (el.labels?.length) return [...el.labels].map(l => { const c = l.cloneNode(true); c.querySelectorAll("select, textarea").forEach(n => n.remove()); return text(c); }).join(" ");
  if (el.tagName === "INPUT" && ["submit", "button", "reset"].includes(el.type)) return el.value;
  // Text of the control without parts hidden from screen readers (a badge's visible number, icons).
  return words(el) || el.getAttribute("title") || el.getAttribute("placeholder") || "";
}

/** What kind of control it is, in ARIA words, and so what can be done with it. */
export function roleOf(el) {
  const role = el.getAttribute("role");
  if (role) return role;
  const tag = el.tagName.toLowerCase();
  if (tag === "a") return "link";
  if (tag === "select") return "combobox";
  if (tag === "textarea") return "textbox";
  if (tag === "input") return { checkbox: "checkbox", radio: "radio", range: "slider", file: "file", submit: "button", button: "button", reset: "button" }[el.type] ?? (el.type === "search" ? "searchbox" : "textbox");
  return "button";
}

// A text input with role=combobox (joinery's Combobox) is typed into; the options it then shows are listed as
// role=option controls to click. A <select> is chosen from by value.
const actionsOf = (el, role) => (role === "combobox" && el.tagName !== "SELECT" ? ["fill"] : ACTIONS[role] ?? ["click"]);
const ACTIONS = { checkbox: ["check", "uncheck"], switch: ["check", "uncheck"], radio: ["check"], textbox: ["fill"], searchbox: ["fill"], slider: ["fill"], combobox: ["choose"], file: [] };

function stateOf(el, role) {
  const s = {};
  if (disabled(el)) s.disabled = true;
  if (el.getAttribute("aria-busy") === "true") s.busy = true;
  for (const key of ["pressed", "expanded", "selected", "current", "invalid"]) {
    const v = el.getAttribute(`aria-${key}`);
    if (v !== null && v !== "false") s[key] = v === "true" ? true : v;
  }
  const hide = secret(el);
  if (role === "checkbox" || role === "radio" || role === "switch") s.checked = hide ? "(hidden)" : el.checked ?? el.getAttribute("aria-checked") === "true";
  if (el.tagName === "SELECT") {
    s.value = hide ? (el.value ? "(hidden)" : "") : el.value;
    // In a private region the agent can still choose, but only by value it already knows: no option list.
    if (!hide) s.options = [...el.options].map(o => ({ value: o.value, text: text(o) }));
  } else if ("value" in el && ["textbox", "searchbox", "slider", "combobox"].includes(role)) s.value = hide ? (el.value ? "(hidden)" : "") : el.value;
  if (el.required || el.getAttribute("aria-required") === "true") s.required = true;
  return s;
}

/**
 * root: where to look (default document). allow: a selector; only controls inside it are listed and
 * acted on (default: everything under root). confirm({ ref, name, action, text }): called before acting on a
 * control inside [data-agent-confirm]; return true (or a promise of true) to go ahead.
 */
export function createAgentBridge({ root = document, allow = null, confirm = null } = {}) {
  const refs = new WeakMap(), byRef = new Map();
  let next = 1;
  const refFor = el => {
    if (!refs.has(el)) { const r = `c${next++}`; refs.set(el, r); byRef.set(r, new WeakRef(el)); }
    return refs.get(el);
  };
  const inScope = el => !allow || el.closest(allow) != null;
  const controls = () => [...root.querySelectorAll(CONTROLS)].filter(el => inScope(el) && visible(el));

  /** The controls a person could use now: [{ ref, role, name, component, state, actions }]. */
  function snapshot() {
    return controls().map(el => {
      const role = roleOf(el);
      // The nearest block class (jn-field, jn-calendar), skipping element classes like jn-calendar__day.
      let component = null;
      for (let n = el; n && n !== root && !component; n = n.parentElement) component = [...(n.classList ?? [])].find(c => /^jn-[a-z]+(-[a-z]+)*$/.test(c)) ?? null;
      const state = stateOf(el, role);
      const actions = state.disabled ? [] : actionsOf(el, role);
      return { ref: refFor(el), role, name: nameOf(el), component, state, actions };
    });
  }

  /** Does action on the control ref (from snapshot). value: the text for fill, the option value for choose. */
  async function act(ref, action, value) {
    const el = byRef.get(ref)?.deref();
    const role = el ? roleOf(el) : null;
    // Checked again after a confirmation: the page may have changed while the person was answering.
    const check = () => {
      if (!el || !el.isConnected) throw new Error(`No control ${ref}: take a new snapshot`);
      if (!inScope(el) || !visible(el)) throw new Error(`${ref} is not available to agents`);
      if (disabled(el)) throw new Error(`${ref} (${nameOf(el)}) is disabled`);
    };
    check();
    const allowed = actionsOf(el, role);
    if (!allowed.includes(action)) throw new Error(`${ref} (${role}) can't ${action}; it can ${allowed.join(", ") || "nothing"}`);
    const asked = el.closest("[data-agent-confirm]");
    if (asked) {
      const ok = confirm && await confirm({ ref, name: nameOf(el), action, text: asked.dataset.agentConfirm || `${action} "${nameOf(el)}"?` });
      if (!ok) throw new Error(`${ref} (${nameOf(el)}) needs a person's confirmation, which was not given`);
      check();
    }
    el.focus?.({ preventScroll: true });
    if (action === "click") el.click();
    else if (action === "check" || action === "uncheck") {
      const on = el.checked ?? el.getAttribute("aria-checked") === "true";
      if (on !== (action === "check")) el.click();
    } else if (action === "fill" || action === "choose") {
      if (action === "choose" && ![...(el.options ?? [])].some(o => o.value === String(value))) throw new Error(`${ref} has no option "${value}"`);
      // The native setter, so frameworks that track the value (React) see the change as typed.
      const proto = Object.getPrototypeOf(el);
      Object.getOwnPropertyDescriptor(proto, "value").set.call(el, String(value ?? ""));
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }
    // Frameworks render after the event; the answer reflects what a person would now see.
    await new Promise(r => requestAnimationFrame(() => r()));
    return el.isConnected && visible(el) ? snapshot().find(c => c.ref === ref) ?? null : null;
  }

  return { snapshot, act };
}
