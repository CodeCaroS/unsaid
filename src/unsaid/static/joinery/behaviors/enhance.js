// Brings server-rendered joinery HTML to life without a framework: the Jinja macros (Python), or any
// page that writes the documented markup. enhance(root) finds every component under root once and
// wires the same behaviors the React, Vue and Svelte components use.
//
// What the app hears: each component dispatches bubbling CustomEvents named "joinery:<event>", with the
// value in event.detail, e.g. joinery:confirm (HoldButton, ConfirmDialog), joinery:change (pressed option,
// switch, checkbox, text, page, theme, the day chosen in a Calendar), joinery:month (the month a Calendar shows, "2026-03"), joinery:close, joinery:cancel, joinery:run (command id),
// joinery:add (File objects), joinery:retry / joinery:remove (file id), joinery:more, joinery:undo,
// joinery:expire, joinery:decide (ids agreed to), joinery:change also for RangeSlider (number or [low, high]), joinery:copy (the value copied), joinery:clear (ActiveFilters), joinery:sort ({ key, direction }, Table), joinery:select (the item's value, Menu; the cell's key, Heatmap), joinery:search (the text typed in a Combobox), joinery:change also for Autocomplete (the text as typed or the suggestion taken), joinery:toggle (open or not, Disclosure and each panel of an Accordion; { value, open } for a TreeView branch), joinery:send (the text, ChatComposer), joinery:change also for Rating (number), TreeView (value) and SplitPanels (share in percent), joinery:click (a Button that is not disabled or busy).
//
// What the app can change: every enhanced element has element.joinery = { get(key), set(key, value),
// destroy() }, for the state a framework would hold: "open" (Dialog, ConfirmDialog, BottomSheet,
// CommandMenu, UndoToast, Drawer, Popover), "value" (ProgressLine), "loading" and "options" (Combobox), "loading" and "disabled" (Button), "value", "today", "min", "max", "marked"
// and "disabled" (Calendar), "value" (SplitPanels; TreeView reads it).
import { labelText } from "./label-text.js";
import "./press.js"; // pressed states on iOS
import { createHold, HOLD_KEYS, holdSpeech, pointerOutside } from "./hold.js";
import { createTooltip } from "./tooltip.js";
import { createSheetDrag } from "./sheet.js";
import { createAnnouncer } from "./announce.js";
import { createCountdown, onUndoKey, UNDO_DURATION, UNDO_KEYS } from "./countdown.js";
import { filterCommands, moveActive } from "./commands.js";
import { isComposing } from "./keys.js";
import { readTheme, saveTheme, applyTheme, STORAGE_KEY } from "./theme-store.js";
import { setVar } from "./css-var.js";
import { placeTimeline } from "./timeline.js";
import { createRangeTrack, moveThumb, placeRange, rangeText } from "./range.js";
import { syncPopover, onPopoverClose, isOpen } from "./popover.js";
import { createMenu } from "./menu.js";
import { createCombobox, COMBOBOX_TEXTS } from "./combobox.js";
import { copyText, COPY_TEXTS, COPIED_MS } from "./copy.js";
import { fill, focusWhenEmpty, folded, toggleValue, refocusAfterRemove, watchStickyHeight } from "./chips.js";
import { nextDirection, sortRows } from "./table.js";
import { keepFocusIn } from "./pages.js";
import { createErrorSummary } from "./error-summary.js";
import { tabFromKey, showTab } from "./tabs.js";
import { toggleItemFromKey, moveTabStop } from "./toggle-group.js";
import { treeAction, applyTree } from "./tree.js";
import { createSplit } from "./split.js";
import { createScrollRow } from "./scroll-row.js";
import { messageToSend, sendsOnKey } from "./composer.js";
import { imageFailed } from "./avatar.js";
import { stepValue, atLimit, readNumber, saidText } from "./number.js";
import { clearInput, PASSWORD_TEXTS } from "./field.js";
import { CALENDAR_TEXTS, MONTH_NAMES, addMonths, calendarMonth, clampDay, dayFromEvent, focusDay } from "./calendar.js";
import { focusCell, heatmapFromEvent, layoutFromGrid, revealCell } from "./heatmap.js";
import { createLineChart } from "./chart.js";

const emit = (el, name, detail) => el.dispatchEvent(new CustomEvent(`joinery:${name}`, { bubbles: true, detail }));
const num = (value, fallback) => (value === undefined || value === "" || Number.isNaN(Number(value)) ? fallback : Number(value));
const on = (el, type, fn, cleanups, options) => { el.addEventListener(type, fn, options); cleanups.push(() => el.removeEventListener(type, fn, options)); };

function controller(el, { get = () => undefined, set = () => {} } = {}, cleanups = []) {
  el.joinery = { get, set, destroy: () => { for (const undo of cleanups.splice(0)) undo(); delete el.joinery; } };
  return el.joinery;
}

// A native <dialog>: "open" drives showModal()/close(); the close event (Escape, close()) tells the app.
// data-open says the page was rendered with open=true: it opens at once, as in the frameworks.
function modal(dialog, cleanups, onClose = () => emit(dialog, "close")) {
  on(dialog, "close", () => { dialog.removeAttribute("data-open"); onClose(); }, cleanups);
  if (dialog.hasAttribute("data-open") && !dialog.open) dialog.showModal();
  return {
    get: key => (key === "open" ? dialog.open : undefined),
    set: (key, value) => {
      if (key !== "open") return;
      dialog.toggleAttribute("data-open", !!value);
      if (value && !dialog.open) dialog.showModal();
      if (!value && dialog.open) dialog.close();
    },
  };
}

const ENHANCERS = {
  // Button: a disabled or busy button swallows the click, so nothing is sent twice.
  "button.jn-button:not(.jn-hold)": (el, c) => {
    on(el, "click", event => {
      if (el.getAttribute("aria-disabled") === "true" || el.getAttribute("aria-busy") === "true") {
        event.preventDefault(); event.stopImmediatePropagation(); return;
      }
      emit(el, "click");
    }, c, { capture: true });
    return {
      get: key => (key === "loading" ? el.getAttribute("aria-busy") === "true" : key === "disabled" ? el.getAttribute("aria-disabled") === "true" : undefined),
      set: (key, value) => {
        const attr = { loading: "aria-busy", disabled: "aria-disabled" }[key];
        if (attr) value ? el.setAttribute(attr, "true") : el.removeAttribute(attr);
      },
    };
  },

  ".jn-hold": (el, c) => {
    const duration = num(el.dataset.duration, 1200);
    setVar(el, "--jn-hold-duration", `${duration}ms`);
    const announce = createAnnouncer(el);
    const hold = createHold({ duration, onChange: s => { el.dataset.state = s; announce(holdSpeech(el, s, el.dataset.confirmedLabel)); }, onConfirm: () => emit(el, "confirm") });
    c.push(() => hold.destroy());
    on(el, "pointerdown", () => hold.start(), c);
    on(el, "pointermove", event => { if (pointerOutside(el, event)) hold.cancel(); }, c);
    for (const type of ["pointerup", "pointercancel", "pointerleave"]) on(el, type, () => hold.cancel(), c);
    on(el, "blur", () => hold.leave(), c);
    on(el, "click", () => { el.focus(); hold.press(); }, c);
    on(el, "keydown", event => {
      if (HOLD_KEYS.includes(event.key)) { event.preventDefault(); if (!event.repeat) hold.start({ key: true }); }
      if (event.key === "Escape" && hold.leave()) event.preventDefault();
    }, c);
    on(el, "keyup", event => { if (HOLD_KEYS.includes(event.key)) { event.preventDefault(); hold.keyUp(); } }, c);
    on(el, "contextmenu", event => event.preventDefault(), c);
  },

  // SegmentedControl outside a ThemeSwitch (that one handles its own).
  // Range slider: thumbs that cannot pass each other, the fill, the values in words; joinery:change with a
  // number (one thumb) or [low, high].
  ".jn-range": (el, c) => {
    const track = el.querySelector(".jn-range__track");
    const inputs = [...el.querySelectorAll(".jn-range__input")];
    const out = el.querySelector(".jn-range__values");
    const current = () => inputs.map(i => Number(i.value));
    placeRange(track);
    c.push(createRangeTrack(track).destroy);
    on(el, "input", event => {
      const i = inputs.indexOf(event.target);
      if (i < 0) return;
      const next = moveThumb(current(), i, event.target.value);
      event.target.value = String(next[i]);
      for (const [k, input] of inputs.entries()) input.setAttribute("aria-valuetext", rangeText(el.dataset.format, next[k]));
      if (out) out.textContent = next.map(v => rangeText(el.dataset.format, v)).join(` ${el.dataset.to ?? "to"} `);
      placeRange(track);
      emit(el, "change", inputs.length === 2 ? next : next[0]);
    }, c);
    return { get: key => (key === "value" ? (inputs.length === 2 ? current() : current()[0]) : undefined) };
  },
  ".jn-segmented": (el, c) => {
    if (el.closest(".jn-theme-switch")) return;
    on(el, "click", event => {
      const option = event.target.closest(".jn-segmented__option");
      if (!option) return;
      for (const o of el.querySelectorAll(".jn-segmented__option")) o.setAttribute("aria-pressed", o === option ? "true" : "false");
      emit(el, "change", option.dataset.value);
    }, c);
  },

  // ToggleGroup: a click flips one button; the arrow keys move the group's one Tab stop.
  ".jn-toggle-group": (el, c) => {
    const items = () => [...el.querySelectorAll(".jn-toggle-group__item")];
    const pressed = () => items().filter(i => i.getAttribute("aria-pressed") === "true").map(i => i.dataset.value);
    on(el, "click", event => {
      const item = event.target.closest(".jn-toggle-group__item");
      if (!item) return;
      item.setAttribute("aria-pressed", String(item.getAttribute("aria-pressed") !== "true"));
      moveTabStop(el, item);
      emit(el, "change", pressed());
    }, c);
    on(el, "keydown", event => {
      const item = toggleItemFromKey(event, el);
      if (!item) return;
      moveTabStop(el, item);
      item.focus();
    }, c);
    on(el, "focusin", event => { if (event.target.matches(".jn-toggle-group__item")) moveTabStop(el, event.target); }, c);
    return {
      get: key => (key === "value" ? pressed() : undefined),
      set: (key, value) => { if (key === "value") for (const i of items()) i.setAttribute("aria-pressed", String((value ?? []).includes(i.dataset.value))); },
    };
  },

  // TreeView: the arrow keys move, open and close; Enter, Space or a click selects (a click also toggles).
  ".jn-tree": (el, c) => {
    const act = a => {
      applyTree(el, a);
      if (a.open || a.close) emit(el, "toggle", { value: (a.open ?? a.close).dataset.value, open: !!a.open });
      if (a.select && a.select.dataset.value !== el.dataset.selected) { el.dataset.selected = a.select.dataset.value; emit(el, "change", a.select.dataset.value); }
    };
    el.dataset.selected = el.querySelector('[role="treeitem"][aria-selected="true"]')?.dataset.value ?? "";
    on(el, "keydown", event => { const a = treeAction(event, el); if (a) act(a); }, c);
    on(el, "click", event => {
      // A click counts on an item's own row, not on the indent of its children.
      const item = event.target.closest(".jn-tree__label")?.parentElement;
      if (!item?.matches('[role="treeitem"]')) return;
      act({ select: item, focus: item });
      if (item.hasAttribute("aria-expanded")) act(item.getAttribute("aria-expanded") === "true" ? { close: item } : { open: item });
    }, c);
    on(el, "focusin", event => { const item = event.target.closest('[role="treeitem"]'); if (item) for (const i of el.querySelectorAll('[role="treeitem"]')) i.tabIndex = i === item ? 0 : -1; }, c);
    return {
      get: key => (key === "value" ? el.dataset.selected || undefined : undefined),
      set: (key, value) => {
        if (key !== "value") return;
        const item = [...el.querySelectorAll('[role="treeitem"]')].find(i => i.dataset.value === value);
        if (!item) return;
        el.dataset.selected = value;
        for (const i of el.querySelectorAll('[role="treeitem"]')) i.setAttribute("aria-selected", String(i === item));
        // Opens the branches above it, so the selected item can be seen and holds the Tab stop.
        for (let p = item.parentElement.closest('[role="treeitem"]'); p; p = p.parentElement.closest('[role="treeitem"]')) applyTree(el, { open: p });
        if (!el.contains(document.activeElement)) for (const i of el.querySelectorAll('[role="treeitem"]')) i.tabIndex = i === item ? 0 : -1;
      },
    };
  },

  // SplitPanels: the separator moves with the pointer and the keyboard; each new share is reported.
  ".jn-split": (el, c) => {
    const split = createSplit(el, { onChange: v => emit(el, "change", v) });
    c.push(() => split.destroy());
    const sep = el.querySelector(":scope > .jn-split__separator");
    return { get: key => (key === "value" ? Number(sep?.getAttribute("aria-valuenow")) : undefined), set: (key, v) => { if (key === "value") split.set(v); } };
  },

  // ScrollRow: the buttons move the row by what is in view; the count follows once it rests.
  ".jn-scroll-row": (el, c) => { c.push(createScrollRow(el).destroy); },

  // ImageViewer: its button opens the Dialog inside it, which closes itself like any Dialog.
  ".jn-image-viewer": (el, c) => {
    const dialog = el.querySelector(":scope > .jn-dialog");
    const button = el.querySelector(":scope > .jn-button");
    if (dialog && button) on(button, "click", () => { if (!dialog.open) dialog.showModal(); }, c);
  },

  // Table: a sortable header sorts the rows in place (by cell text, numbers for numeric columns).
  ".jn-table": (el, c) => {
    const heads = [...el.querySelectorAll("thead th")];
    let sort = null;
    const current = heads.find(th => th.hasAttribute("aria-sort"));
    if (current) sort = { key: current.querySelector(".jn-table__sort")?.dataset.key, direction: current.getAttribute("aria-sort") };
    on(el, "click", event => {
      const button = event.target.closest(".jn-table__sort");
      if (!button) return;
      const key = button.dataset.key, th = button.closest("th"), index = heads.indexOf(th);
      sort = { key, direction: nextDirection(sort, key) };
      const body = el.querySelector("tbody");
      const rows = [...body.rows].map(tr => ({ tr, [key]: tr.cells[index]?.textContent ?? "" }));
      for (const r of sortRows(rows, { key, numeric: th.classList.contains("jn-table__head--numeric") }, sort.direction)) body.append(r.tr);
      for (const h of heads) if (h === th) h.setAttribute("aria-sort", sort.direction); else h.removeAttribute("aria-sort");
      emit(el, "sort", { ...sort });
    }, c);
  },

  ".jn-switch": (el, c) => {
    on(el, "click", () => {
      if (el.getAttribute("aria-disabled") === "true") return;
      const checked = el.getAttribute("aria-checked") !== "true";
      el.setAttribute("aria-checked", String(checked));
      emit(el, "change", checked);
    }, c);
  },

  ".jn-check__input": (el, c) => { on(el, "change", () => emit(el, "change", el.checked), c); },
  // Number field: − and + step within min and max, the new value is said in the status; joinery:change with a
  // number, or null when the input is empty.
  ".jn-number": (el, c) => {
    const input = el.querySelector(".jn-number__input");
    const buttons = [...el.querySelectorAll(".jn-number__step")];
    const status = el.querySelector('[role="status"]');
    const unit = el.querySelector(".jn-field__affix")?.textContent;
    const limits = () => ({ min: input.min, max: input.max, step: input.step, locked: input.disabled || input.readOnly });
    const mark = () => buttons.forEach((b, i) => {
      if (atLimit(readNumber(input), i === 0 ? -1 : 1, limits())) b.setAttribute("aria-disabled", "true");
      else b.removeAttribute("aria-disabled");
    });
    on(el, "click", event => {
      const i = buttons.indexOf(event.target.closest(".jn-number__step"));
      if (i < 0) return;
      const direction = i === 0 ? -1 : 1;
      if (atLimit(readNumber(input), direction, limits())) return;
      const next = stepValue(readNumber(input), direction, limits());
      input.value = String(next);
      if (status) status.textContent = saidText(next, unit, status.textContent);
      mark();
      // Form code listening for input and change hears a press as it hears typing.
      stepping = true;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
      stepping = false;
      emit(el, "change", next);
    }, c);
    let stepping = false;
    on(input, "input", () => { mark(); if (!stepping) emit(el, "change", readNumber(input)); }, c);
    return {
      get: key => (key === "value" ? readNumber(input) : undefined),
      set: (key, value) => { if (key === "value") { input.value = value ?? ""; mark(); } },
    };
  },
  // Avatar: a picture that is missing or fails to load is hidden, so the initials under it show.
  // TextField's clear button: shown while the field has text; a press empties it as typing would.
  ".jn-field__clear": (el, c) => {
    const input = el.closest(".jn-field__group")?.querySelector(".jn-field__control");
    if (!input) return;
    const sync = () => { el.hidden = !input.value || input.disabled || input.readOnly; };
    sync();
    on(input, "input", sync, c);
    on(el, "click", () => clearInput(input), c);
  },
  // PasswordField: the toggle shows and hides the password, says so once, and hides it again on submit.
  ".jn-password": (el, c) => {
    const input = el.querySelector(".jn-password__input");
    const toggle = el.querySelector(".jn-password__toggle");
    const status = el.querySelector('[role="status"]');
    if (!input || !toggle) return;
    const t = { ...PASSWORD_TEXTS, ...JSON.parse(el.dataset.texts || "{}") };
    const show = visible => {
      input.type = visible ? "text" : "password";
      const [now, other] = toggle.children;
      if (now) now.textContent = visible ? t.hide : t.show;
      if (other) other.textContent = visible ? t.show : t.hide;
      toggle.setAttribute("aria-label", visible ? t.hideName : t.showName);
      if (status) status.textContent = visible ? t.shown : t.hidden;
      emit(el, "toggle", visible);
    };
    on(toggle, "click", () => show(input.type === "password"), c);
    on(document, "submit", event => { if (input.type === "text" && event.target.contains(input)) show(false); }, c, true);
  },
  ".jn-avatar__img": (el, c) => {
    if (imageFailed(el)) el.hidden = true;
    on(el, "error", () => { el.hidden = true; }, c);
  },
  // Tabs: a click or (automatic activation) an arrow key selects; the panels are shown and hidden in place.
  ".jn-tabs": (el, c) => {
    const list = el.querySelector(".jn-tabs__list");
    if (!list) return;
    const select = tab => {
      if (tab.getAttribute("aria-selected") === "true") return;
      showTab(el, tab.dataset.value);
      emit(el, "change", tab.dataset.value);
    };
    on(list, "click", event => { const tab = event.target.closest('[role="tab"]'); if (tab) select(tab); }, c);
    on(list, "keydown", event => {
      const tab = tabFromKey(event, list);
      if (!tab) return;
      tab.focus();
      if (el.dataset.activation !== "manual") select(tab);
    }, c);
  },
  // RadioGroup: the browser moves the choice (click, arrow keys); the group reports the chosen value.
  ".jn-rating:not(.jn-rating--display)": (el, c) => { on(el, "change", event => { if (event.target.matches(".jn-rating__input")) emit(el, "change", Number(event.target.value)); }, c); },
  // ChatComposer: Enter (or the button) sends the trimmed text; the field empties and keeps the focus.
  ".jn-composer": (el, c) => {
    const field = el.querySelector(".jn-composer__input");
    const send = () => {
      const text = messageToSend(field.value);
      if (text === null) return;
      emit(el, "send", text);
      field.value = "";
      field.focus();
    };
    on(el, "submit", event => { event.preventDefault(); send(); }, c);
    on(field, "keydown", event => { if (sendsOnKey(event)) { event.preventDefault(); send(); } }, c);
  },
  ".jn-radios": (el, c) => { on(el, "change", event => { if (event.target.matches(".jn-radios__input")) emit(el, "change", event.target.value); }, c); },
  ".jn-field__control:not(.jn-combobox__input, .jn-number__input)": (el, c) => { on(el, "input", () => emit(el, "change", el.value), c); },

  ".jn-progress": el => {
    const apply = () => {
      const now = el.getAttribute("aria-valuenow");
      setVar(el, "--jn-progress", now === null ? undefined : `${now}%`);
      el.classList.toggle("jn-progress--indeterminate", now === null);
    };
    apply();
    return {
      get: key => (key === "value" ? num(el.getAttribute("aria-valuenow"), undefined) : undefined),
      set: (key, value) => {
        if (key !== "value") return;
        if (typeof value === "number") el.setAttribute("aria-valuenow", String(Math.min(100, Math.max(0, value))));
        else el.removeAttribute("aria-valuenow");
        apply();
      },
    };
  },

  ".jn-tooltip": (el, c) => {
    const tip = createTooltip(el, { delay: num(el.dataset.delay, undefined), skip: num(el.dataset.skip, undefined) });
    c.push(() => tip.destroy());
  },

  "dialog.jn-dialog:not(.jn-confirm):not(.jn-sheet):not(.jn-command):not(.jn-drawer)": (el, c) => {
    const close = el.querySelector(":scope > .jn-dialog__bar > .jn-dialog__close");
    if (close) on(close, "click", () => el.close(), c);
    return modal(el, c);
  },

  ".jn-confirm": (el, c) => {
    let decided = false;
    const [cancel, confirm] = el.querySelectorAll(".jn-dialog__actions .jn-button");
    const choose = name => { decided = true; emit(el, name); el.close(); };
    on(cancel, "click", () => choose("cancel"), c);
    on(confirm, "click", () => choose("confirm"), c);
    return modal(el, c, () => { if (!decided) emit(el, "cancel"); decided = false; });
  },

  ".jn-sheet": (el, c) => {
    const drag = createSheetDrag(el, el.querySelector(".jn-sheet__bar"), { onDismiss: () => el.close() });
    c.push(() => drag.destroy());
    on(el.querySelector(".jn-sheet__close"), "click", () => el.close(), c);
    return modal(el, c);
  },

  ".jn-drawer": (el, c) => {
    on(el.querySelector(".jn-drawer__close"), "click", () => el.close(), c);
    return modal(el, c);
  },

  // Popover: the browser opens and closes it; "open" lets the app do it too, joinery:close tells the app.
  ".jn-popover": (el, c) => {
    const trigger = el.querySelector(".jn-popover__trigger");
    const panel = el.querySelector(".jn-popover__panel");
    c.push(onPopoverClose(panel, () => { el.removeAttribute("data-open"); emit(el, "close"); }));
    if (el.hasAttribute("data-open")) syncPopover(panel, trigger, true);
    return {
      get: key => (key === "open" ? isOpen(panel) : undefined),
      set: (key, value) => { if (key === "open") { el.toggleAttribute("data-open", !!value); syncPopover(panel, trigger, value); } },
    };
  },

  // Combobox: filtering, the active option and the status line come from createCombobox. With several
  // choices the chips are rebuilt here from the new value, as a framework would render them.
  ".jn-combobox": (el, c) => {
    const chosen = el.querySelector(".jn-combobox__chosen");
    const list = el.querySelector(".jn-combobox__list");
    const labelOf = value => [...el.querySelectorAll('[role="option"], .jn-combobox__chip')]
      .find(x => x.dataset.value === value)?.textContent.trim() || value;
    const chips = values => {
      const labels = Object.fromEntries(values.map(v => [v, labelOf(v)]));
      chosen.replaceChildren(...values.map(v => {
        const li = document.createElement("li");
        const button = document.createElement("button");
        const x = document.createElement("span");
        button.type = "button"; button.className = "jn-combobox__chip"; button.dataset.value = v;
        button.setAttribute("aria-label", fill(el.dataset.textRemove ?? COMBOBOX_TEXTS.remove, { label: labels[v] }));
        x.className = "jn-combobox__x"; x.setAttribute("aria-hidden", "true");
        button.append(labels[v], x); li.append(button);
        return li;
      }));
    };
    const ctl = createCombobox(el, {
      onChange: value => { if (chosen) chips(value); emit(el, "change", value); ctl.refresh(); },
      onSearch: query => emit(el, "search", query),
    });
    c.push(() => ctl.destroy());
    return {
      get: key => (key === "value" ? (chosen ? [...chosen.querySelectorAll(".jn-combobox__chip")].map(b => b.dataset.value) : el.dataset.value)
        : key === "loading" ? list.getAttribute("aria-busy") === "true" : undefined),
      set: (key, value) => {
        if (key === "loading") { value ? list.setAttribute("aria-busy", "true") : list.removeAttribute("aria-busy"); ctl.refresh(); }
        // New options, e.g. results the page fetched after joinery:search: [{ value, label }]. An Autocomplete's
        // suggestions are plain strings.
        if (key === "options" || key === "suggestions") {
          value = value.map(o => (typeof o === "string" ? { value: o, label: o } : o));
          const id = el.querySelector(".jn-combobox__input").id;
          const values = chosen ? [...chosen.querySelectorAll(".jn-combobox__chip")].map(b => b.dataset.value) : [];
          list.replaceChildren(...value.map((o, i) => {
            const li = document.createElement("li");
            li.id = `${id}-opt-${i}`; li.className = "jn-combobox__option"; li.setAttribute("role", "option");
            li.dataset.value = o.value; li.setAttribute("aria-selected", String(values.includes(o.value)));
            li.textContent = o.label;
            return li;
          }));
          ctl.refresh();
        }
      },
    };
  },

  // Disclosure: the browser opens and closes it; joinery:toggle says the new state.
  // A Disclosure reports true or false; a panel of an Accordion reports { index, open } from the Accordion, as the frameworks do.
  ".jn-disclosure": (el, c) => {
    const group = el.parentElement?.matches(".jn-accordion") ? el.parentElement : null; // its own panel, not a Disclosure inside one
    on(el, "toggle", () => {
      if (group) emit(group, "toggle", { index: [...group.querySelectorAll(":scope > .jn-disclosure")].indexOf(el), open: el.open });
      else emit(el, "toggle", el.open);
    }, c);
  },

  // Menu: keyboard, typeahead and the context-menu position; joinery:select with the item's data-value.
  ".jn-menu": (el, c) => {
    const menu = createMenu(el, { onSelect: value => emit(el, "select", value) });
    c.push(() => menu.destroy());
  },

  // Timeline: places the blocks from their data-* and fires joinery:seek with an event's start.
  ".jn-timeline": (el, c) => {
    placeTimeline(el);
    on(el, "click", event => {
      const block = event.target.closest(".jn-timeline__block");
      if (block) emit(el, "seek", Number(block.dataset.start));
    }, c);
  },

  // CopyButton: the value is in data-value; texts other than the defaults in data-copied / data-failed.
  ".jn-copy": (el, c) => {
    const button = el.querySelector(".jn-copy__button");
    const status = el.querySelector(".jn-copy__status");
    let timer = null;
    c.push(() => clearTimeout(timer));
    on(button, "click", async () => {
      clearTimeout(timer);
      const ok = await copyText(button.dataset.value ?? "");
      status.textContent = ok ? el.dataset.copied ?? COPY_TEXTS.copied : el.dataset.failed ?? COPY_TEXTS.failed;
      if (ok) { timer = setTimeout(() => { status.textContent = ""; }, COPIED_MS); emit(el, "copy", button.dataset.value); }
    }, c);
  },

  // FilterChips: each chip toggles; joinery:change gets the chosen values in the order of the options.
  ".jn-chips": (el, c) => {
    const chips = [...el.querySelectorAll(".jn-chip")];
    const options = chips.map(b => ({ value: b.dataset.value }));
    const chosen = () => chips.filter(b => b.getAttribute("aria-pressed") === "true").map(b => b.dataset.value);
    const more = el.querySelector(".jn-chips__more");
    const visible = el.dataset.visible === undefined ? -1 : Number(el.dataset.visible);
    let expanded = false, keep = null;
    const refold = () => {
      if (visible < 0) return;
      const { hidden, count } = folded(options, chosen(), visible, expanded, keep);
      chips.forEach((b, i) => { b.parentElement.hidden = hidden[i]; });
      if (more) {
        more.setAttribute("aria-expanded", String(expanded));
        more.querySelector(".jn-button__label").textContent = expanded ? more.dataset.less : fill(more.dataset.more, { n: count });
        more.hidden = !expanded && count === 0;
      }
    };
    on(el, "click", event => {
      const chip = event.target.closest(".jn-chip");
      if (chip) {
        const values = toggleValue(options, chosen(), chip.dataset.value);
        for (const b of chips) b.setAttribute("aria-pressed", String(values.includes(b.dataset.value)));
        keep = chip.dataset.value;
        refold();
        emit(el, "change", values);
      } else if (more && event.target.closest(".jn-chips__more")) { keep = null; expanded = !expanded; refold(); }
    }, c);
    return { get: key => (key === "value" ? chosen() : undefined) };
  },

  // ActiveFilters: the app removes the chip (or renders the page again); focus then moves on.
  ".jn-active-filters": (el, c) => {
    on(el, "click", event => {
      const remove = event.target.closest(".jn-chip__remove");
      if (remove) {
        const index = [...el.querySelectorAll(".jn-chip__remove")].indexOf(remove);
        emit(el, "remove", remove.dataset.id);
        requestAnimationFrame(() => refocusAfterRemove(el, index));
      } else if (event.target.closest(".jn-active-filters__clear")) emit(el, "clear");
    }, c);
    // A server page (htmx, fetch) swaps the group out after a remove. Only if focus was in it and fell to
    // the page's start: a new group with filters gets focus on its first remove button, none left sends it to emptyFocus.
    if (el.dataset.emptyFocus && typeof MutationObserver !== "undefined") {
      let inside = false;
      on(el.ownerDocument, "focusin", event => { inside = el.contains(event.target); }, c);
      const observer = new MutationObserver(() => {
        if (el.isConnected) return;
        observer.disconnect();
        const active = document.activeElement;
        if (!inside || (active && active !== document.body)) return;
        const next = document.querySelector(`.jn-active-filters[data-empty-focus="${CSS.escape(el.dataset.emptyFocus)}"] .jn-chip__remove`);
        next ? next.focus() : focusWhenEmpty(el.dataset.emptyFocus);
      });
      observer.observe(el.ownerDocument.body, { childList: true, subtree: true });
      c.push(() => observer.disconnect());
    }
  },

  ".jn-filterbar--sticky": (el, c) => { c.push(watchStickyHeight(el)); },

  ".jn-command": (el, c) => {
    const input = el.querySelector(".jn-command__input");
    const list = el.querySelector(".jn-command__list");
    const prefix = `${el.id}-`;
    const options = [...list.children];
    const commands = options.map(o => ({
      id: o.dataset.id ?? o.id.slice(prefix.length),
      label: labelText(o.querySelector(".jn-command__label")),
      keywords: o.dataset.keywords ? o.dataset.keywords.split(",") : undefined, el: o,
    }));
    let shown = commands, active = 0;
    const empty = el.querySelector(".jn-command__empty");
    const render = () => {
      list.replaceChildren(...shown.map(x => x.el));
      shown.forEach((x, i) => x.el.setAttribute("aria-selected", i === active ? "true" : "false"));
      const current = shown[active];
      current ? input.setAttribute("aria-activedescendant", current.el.id) : input.removeAttribute("aria-activedescendant");
      current?.el.scrollIntoView?.({ block: "nearest" });
      // The status is always there; its text changes, so it is announced.
      if (empty) empty.textContent = shown.length ? "" : empty.dataset.emptyText;
    };
    const run = command => { if (command) { emit(el, "run", command.id); el.close(); } };
    on(input, "input", () => { shown = filterCommands(commands, input.value); active = 0; render(); }, c);
    on(input, "keydown", event => {
      if (isComposing(event)) return;
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        active = moveActive(Math.min(active, shown.length - 1), event.key === "ArrowDown" ? 1 : -1, shown.length);
        render();
      } else if (event.key === "Enter") { event.preventDefault(); run(shown[active]); }
    }, c);
    on(list, "pointermove", event => { const i = shown.findIndex(x => x.el.contains(event.target)); if (i >= 0 && i !== active) { active = i; render(); } }, c);
    on(list, "click", event => run(shown.find(x => x.el.contains(event.target))), c);
    const m = modal(el, c);
    return {
      get: m.get,
      set: (key, value) => {
        if (key === "open" && value && !el.open) { input.value = ""; shown = commands; active = 0; render(); }
        m.set(key, value);
      },
    };
  },

  // UndoToast, and Toast (jn-toast--plain): the same box without Undo.
  // Toast stack: one countdown per shown toast; when it ends the toast goes, the next waiting one shows and
  // joinery:expire carries the id. set("toasts", [{ id, message }]) makes the stack match the list: new ones
  // are added (waiting until there is room), ones no longer listed go. Unlike the frameworks, where the app
  // takes an expired toast out of its list, the server page has no app list, so the stack removes it itself.
  ".jn-toasts": (el, c) => {
    const duration = num(el.dataset.duration, 4000), max = num(el.dataset.max, 3);
    const running = new Map();
    const dismissLabel = el.dataset.dismissLabel ?? "Dismiss";
    const expire = box => { running.get(box)?.stop(); running.delete(box); box.remove(); emit(el, "expire", box.dataset.id); sync(); };
    const boxes = () => [...el.querySelectorAll(":scope > .jn-toast__box")];
    const sync = () => {
      for (const [i, box] of boxes().entries()) {
        box.hidden = i >= max;
        if (!box.hidden && !running.has(box)) running.set(box, createCountdown(box, duration, () => expire(box)));
      }
    };
    sync();
    // duration 0: nothing goes by itself, each toast has a Dismiss button.
    on(el, "click", event => {
      const box = event.target.closest(".jn-toast__dismiss")?.closest(".jn-toast__box");
      if (box) { running.get(box)?.returnFocus(); expire(box); }
    }, c);
    c.push(() => { for (const countdown of running.values()) countdown.stop(); running.clear(); });
    return {
      get: key => (key === "toasts" ? boxes().map(b => ({ id: b.dataset.id, message: b.querySelector(".jn-toast__message").textContent })) : undefined),
      set: (key, value) => {
        if (key !== "toasts") return;
        const wanted = new Set((value ?? []).map(t => String(t.id)));
        for (const box of boxes()) {
          if (wanted.has(box.dataset.id)) continue;
          running.get(box)?.stop(); running.delete(box); box.remove();
        }
        const have = new Set(boxes().map(b => b.dataset.id));
        for (const t of value ?? []) {
          if (have.has(String(t.id))) continue;
          const box = Object.assign(document.createElement("div"), { className: "jn-toast__box", hidden: true });
          box.dataset.id = t.id;
          box.append(Object.assign(document.createElement("p"), { className: "jn-toast__message", textContent: t.message }));
          if (duration === 0) {
            const dismiss = Object.assign(document.createElement("button"), { type: "button", className: "jn-toast__dismiss", textContent: dismissLabel });
            dismiss.setAttribute("aria-label", `${dismissLabel}: ${t.message}`);
            box.append(dismiss);
          }
          el.append(box);
        }
        sync();
      },
    };
  },
  ".jn-toast": (el, c) => {
    if (el.classList.contains("jn-toasts")) return;
    const plain = el.classList.contains("jn-toast--plain");
    const duration = num(el.dataset.duration, plain ? 4000 : UNDO_DURATION);
    let countdown = null, offKey = null;
    // The message's own text, without the hidden words about the shortcut.
    const first = el.querySelector(".jn-toast__message")?.cloneNode(true);
    if (!plain) first?.lastElementChild?.remove();
    let message = first?.textContent ?? "";
    // Own words come as data attributes, so a toast rendered closed knows them too.
    const { undoHint = "Control Z or Command Z undoes it.", dismissLabel = "Dismiss", undoLabel = "Undo" } = el.dataset;
    const close = () => { countdown?.stop(); countdown = null; offKey?.(); offKey = null; el.replaceChildren(); };
    const undone = () => { countdown?.returnFocus(); close(); emit(el, "undo"); };
    const dismissed = () => { countdown?.returnFocus(); close(); emit(el, "expire"); };
    const open = () => {
      close();
      const box = Object.assign(document.createElement("div"), { className: "jn-toast__box" });
      const p = Object.assign(document.createElement("p"), { className: "jn-toast__message", textContent: message });
      const undo = Object.assign(document.createElement("button"), { type: "button", className: "jn-toast__undo", textContent: undoLabel });
      undo.setAttribute("aria-keyshortcuts", UNDO_KEYS);
      undo.addEventListener("click", undone);
      if (!plain) p.append(Object.assign(document.createElement("span"), { className: "jn-sr", textContent: ` ${undoHint}` }));
      box.append(...(plain ? [p] : [p, undo]));
      if (duration === 0) {
        const dismiss = Object.assign(document.createElement("button"), { type: "button", className: "jn-toast__dismiss", textContent: dismissLabel });
        dismiss.addEventListener("click", dismissed);
        box.append(dismiss);
      }
      el.append(box);
      if (!plain) offKey = onUndoKey(el, undone);
      countdown = createCountdown(box, duration, () => { close(); emit(el, "expire"); });
    };
    // A toast rendered open by the server starts its countdown now.
    if (el.querySelector(".jn-toast__box")) open();
    c.push(close);
    return {
      get: key => (key === "open" ? !!el.querySelector(".jn-toast__box") : undefined),
      set: (key, value) => {
        if (key === "message") { message = value; if (el.firstChild) open(); }
        if (key === "open") value ? open() : close();
      },
    };
  },

  ".jn-upload": (el, c) => {
    const zone = el.querySelector(".jn-upload__zone");
    const input = el.querySelector(".jn-upload__input");
    const files = list => { if (list.length) emit(el, "add", input.multiple ? list : list.slice(0, 1)); };
    const over = event => { if (event.dataTransfer?.types?.includes("Files")) { event.preventDefault(); zone.dataset.dragging = ""; } };
    on(zone, "dragenter", over, c);
    on(zone, "dragover", over, c);
    on(zone, "dragleave", event => { if (!zone.contains(event.relatedTarget)) delete zone.dataset.dragging; }, c);
    on(zone, "drop", event => { event.preventDefault(); delete zone.dataset.dragging; files([...(event.dataTransfer?.files ?? [])]); }, c);
    on(input, "change", () => { const list = [...input.files]; input.value = ""; files(list); }, c);
    on(el, "click", event => {
      const button = event.target.closest(".jn-upload__actions .jn-button");
      if (!button || button.getAttribute("aria-disabled") === "true") return;
      const id = button.closest(".jn-upload__file")?.dataset.id;
      const isRetry = button === button.parentElement.firstElementChild && button.closest(".jn-upload__file").dataset.state === "failed";
      emit(el, isRetry ? "retry" : "remove", id);
    }, c);
  },

  ".jn-pagination": (el, c) => {
    on(el, "click", event => {
      const button = event.target.closest("button.jn-pagination__link");
      if (button) emit(el, "change", Number(button.dataset.page));
    }, c);
  },

  // Error summary: rendered by the server after a failed submit; it takes focus and its links focus their fields.
  ".jn-error-summary": (el, c) => {
    const summary = createErrorSummary(el);
    c.push(() => summary.destroy());
    // Shown again after another failed submit without a page load: set("attempt", n) moves focus back.
    return { set: key => { if (key === "attempt") el.focus(); } };
  },

  ".jn-more": (el, c) => {
    on(el, "click", event => {
      const button = event.target.closest(".jn-button");
      if (button && button.getAttribute("aria-busy") !== "true") emit(el, "more");
    }, c);
    c.push(keepFocusIn(el, where => where.querySelector(".jn-more__status")));
  },

  ".jn-consent": (el, c) => {
    const list = el.querySelector(".jn-consent__purposes");
    const boxes = () => [...(list?.querySelectorAll(".jn-check__input") ?? [])];
    const ids = () => boxes().map(b => b.id.slice(el.getAttribute("aria-labelledby").replace(/-title$/, "").length + 1));
    const [reject, accept, third] = el.querySelectorAll(".jn-consent__actions .jn-button");
    on(reject, "click", () => emit(el, "decide", []), c);
    on(accept, "click", () => emit(el, "decide", ids()), c);
    if (third) on(third, "click", () => {
      if (list?.hidden) {
        list.hidden = false;
        third.querySelector(".jn-button__label").textContent = el.dataset.saveLabel ?? "Save choice";
        boxes()[0]?.focus();
      } else {
        const all = ids();
        emit(el, "decide", boxes().map((b, i) => (b.checked ? all[i] : null)).filter(Boolean));
      }
    }, c);
  },

  ".jn-heatmap": (el, c) => {
    const grid = el.querySelector(".jn-heatmap__grid");
    const scroller = el.querySelector(".jn-heatmap__scroll");
    const stop = grid.querySelector('.jn-heatmap__cell[tabindex="0"]');
    if (stop) revealCell(scroller, stop.dataset.key);
    on(grid, "keydown", event => { const to = heatmapFromEvent(event, grid, layoutFromGrid(grid)); if (to) focusCell(grid, to); }, c);
    on(grid, "click", event => { const cell = event.target.closest("button.jn-heatmap__cell"); if (cell) emit(el, "select", cell.dataset.key); }, c);
  },

  // LineChart: the points one at a time, with a tooltip (chart.js createLineChart).
  ".jn-chart--line": (el, c) => { const ctl = createLineChart(el); c.push(() => ctl.destroy()); },

  // Calendar: the server drew one month; other months are drawn here from the data attributes on the root,
  // read again on every draw, so an app that changes them (or calls el.joinery.set) is shown the next time.
  ".jn-calendar": (el, c) => {
    const grid = el.querySelector(".jn-calendar__grid");
    const [previous, next] = el.querySelectorAll(".jn-calendar__step");
    const list = name => (el.dataset[name] ? el.dataset[name].split(" ") : []);
    const settings = () => ({
      today: el.dataset.today, min: el.dataset.min, max: el.dataset.max, marked: list("markedDays"), disabled: list("disabledDays"),
      weekStart: Number(grid.dataset.weekStart ?? 1), monthNames: el.dataset.monthNames ? el.dataset.monthNames.split("|") : MONTH_NAMES,
      markedLabel: el.dataset.markedLabel ?? CALENDAR_TEXTS.marked,
    });
    let active = grid.querySelector('.jn-calendar__day[tabindex="0"]')?.dataset.date;
    if (!active) return;
    const draw = () => {
      const view = calendarMonth({ ...settings(), active, value: el.dataset.value });
      el.querySelector(".jn-calendar__title").textContent = view.title;
      grid.setAttribute("aria-label", view.title);
      for (const [button, month] of [[previous, view.previous], [next, view.next]]) {
        if (month) button.removeAttribute("aria-disabled"); else button.setAttribute("aria-disabled", "true");
      }
      const body = document.createElement("tbody");
      for (const row of view.rows) {
        const tr = body.appendChild(document.createElement("tr"));
        for (const cell of row) {
          const td = tr.appendChild(document.createElement("td"));
          td.className = "jn-calendar__slot";
          if (!cell) continue;
          if (cell.selected) td.setAttribute("aria-selected", "true");
          const day = td.appendChild(document.createElement("button"));
          Object.assign(day, { type: "button", className: "jn-calendar__day", tabIndex: cell.stop ? 0 : -1, textContent: String(cell.day) });
          day.dataset.date = cell.date;
          day.setAttribute("aria-label", cell.label);
          if (cell.selected) day.setAttribute("aria-pressed", "true");
          if (cell.today) day.setAttribute("aria-current", "date");
          if (cell.disabled) day.setAttribute("aria-disabled", "true");
          if (cell.marked) day.dataset.marked = "";
        }
      }
      grid.tBodies[0].replaceWith(body);
    };
    // Within the month shown, the chosen day and the Tab stop change in place, so the focused button stays.
    const mark = () => {
      for (const day of grid.querySelectorAll(".jn-calendar__day")) {
        day.tabIndex = day.dataset.date === active ? 0 : -1;
        // The td carries the grid's selection, the focused button says it is chosen (aria-pressed).
        const chosen = day.dataset.date === el.dataset.value;
        if (chosen) { day.parentElement.setAttribute("aria-selected", "true"); day.setAttribute("aria-pressed", "true"); }
        else { day.parentElement.removeAttribute("aria-selected"); day.removeAttribute("aria-pressed"); }
      }
    };
    const move = (to, focus) => {
      const month = active.slice(0, 7);
      active = clampDay(to, el.dataset.min, el.dataset.max);
      if (active.slice(0, 7) !== month) { draw(); emit(el, "month", active.slice(0, 7)); } else mark();
      if (focus) focusDay(grid, active);
    };
    on(grid, "keydown", event => { const to = dayFromEvent(event, grid, "rows"); if (to) move(to, true); }, c);
    on(grid, "click", event => {
      const day = event.target.closest(".jn-calendar__day");
      if (!day || day.getAttribute("aria-disabled") === "true") return;
      active = day.dataset.date;
      const changed = el.dataset.value !== active;
      el.dataset.value = active;
      mark();
      if (changed) emit(el, "change", active);
    }, c);
    for (const [button, n] of [[previous, -1], [next, 1]]) {
      on(button, "click", () => { if (button.getAttribute("aria-disabled") !== "true") move(addMonths(active, n), false); }, c);
    }
    const ATTRS = { value: "value", today: "today", min: "min", max: "max", marked: "markedDays", disabled: "disabledDays" };
    return {
      get: key => (key === "value" ? el.dataset.value : undefined),
      set: (key, value) => {
        if (!(key in ATTRS)) return;
        const text = Array.isArray(value) ? value.join(" ") : value;
        if (text) el.dataset[ATTRS[key]] = text; else delete el.dataset[ATTRS[key]];
        if (key === "value" && value) active = clampDay(value, el.dataset.min, el.dataset.max);
        draw();
      },
    };
  },

  ".jn-theme-switch": (el, c) => {
    const [modes, themes] = el.querySelectorAll(".jn-segmented");
    const key = el.dataset.storageKey ?? STORAGE_KEY;
    const values = themes ? [...themes.querySelectorAll(".jn-segmented__option")].map(o => o.dataset.value) : ["plain"];
    let choice = readTheme({ key, themes: values });
    const show = () => {
      for (const [group, value] of [[modes, choice.scheme], [themes, choice.theme]]) {
        for (const o of group?.querySelectorAll(".jn-segmented__option") ?? []) o.setAttribute("aria-pressed", o.dataset.value === value ? "true" : "false");
      }
    };
    show();
    applyTheme(choice);
    const pick = part => { choice = { ...choice, ...part }; show(); saveTheme(choice, { key }); applyTheme(choice); emit(el, "change", { ...choice }); };
    on(modes, "click", event => { const o = event.target.closest(".jn-segmented__option"); if (o) pick({ scheme: o.dataset.value }); }, c);
    if (themes) on(themes, "click", event => { const o = event.target.closest(".jn-segmented__option"); if (o) pick({ theme: o.dataset.value }); }, c);
  },
};

/** Wires every joinery component under root (an element or document) that isn't wired yet. */
export function enhance(root = document) {
  const done = [];
  for (const [selector, wire] of Object.entries(ENHANCERS)) {
    const found = [...root.querySelectorAll(selector)];
    if (root instanceof Element && root.matches(selector)) found.unshift(root);
    for (const el of found) {
      if (el.joinery?.wired?.includes(selector)) continue;
      const cleanups = [];
      const api = wire(el, cleanups) ?? {};
      const previous = el.joinery;
      const mine = controller(el, api, cleanups);
      // A second enhancer on the same element adds to the first instead of replacing its get, set and destroy.
      if (previous) {
        el.joinery = {
          get: key => mine.get(key) ?? previous.get(key),
          set: (key, value) => { previous.set(key, value); mine.set(key, value); },
          destroy: () => { mine.destroy(); previous.destroy(); delete el.joinery; },
        };
      }
      el.joinery.wired = [...(previous?.wired ?? []), selector];
      done.push(el);
    }
  }
  return { elements: done, destroy: () => { for (const el of done) el.joinery?.destroy(); } };
}
