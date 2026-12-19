// Brings server-rendered joinery HTML to life without a framework: the Jinja macros (Python), or any
// page that writes the documented markup. enhance(root) finds every component under root once and
// wires the same behaviors the React, Vue and Svelte components use.
//
// What the app hears: each component dispatches bubbling CustomEvents named "joinery:<event>", with the
// value in event.detail, e.g. joinery:confirm (HoldButton, ConfirmDialog), joinery:change (pressed option,
// switch, checkbox, text, page, theme), joinery:close, joinery:cancel, joinery:run (command id),
// joinery:add (File objects), joinery:retry / joinery:remove (file id), joinery:more, joinery:undo,
// joinery:expire, joinery:decide (ids agreed to), joinery:change also for RangeSlider (number or [low, high]), joinery:copy (the value copied), joinery:clear (ActiveFilters), joinery:click (a Button that is not disabled or busy).
//
// What the app can change: every enhanced element has element.joinery = { get(key), set(key, value),
// destroy() }, for the state a framework would hold: "open" (Dialog, ConfirmDialog, BottomSheet,
// CommandMenu, UndoToast, Drawer, Popover), "value" (ProgressLine), "loading" and "disabled" (Button).
import { createHold, HOLD_KEYS } from "./hold.js";
import { createTooltip } from "./tooltip.js";
import { createSheetDrag } from "./sheet.js";
import { createCountdown, UNDO_DURATION } from "./countdown.js";
import { filterCommands, moveActive } from "./commands.js";
import { readTheme, saveTheme, applyTheme, STORAGE_KEY } from "./theme-store.js";
import { setVar } from "./css-var.js";
import { placeTimeline } from "./timeline.js";
import { moveThumb, placeRange, rangeText } from "./range.js";
import { syncPopover, onPopoverClose, isOpen } from "./popover.js";
import { copyText, COPY_TEXTS, COPIED_MS } from "./copy.js";
import { fill, folded, toggleValue, refocusAfterRemove, watchStickyHeight } from "./chips.js";

const emit = (el, name, detail) => el.dispatchEvent(new CustomEvent(`joinery:${name}`, { bubbles: true, detail }));
const num = (value, fallback) => (value === undefined || value === "" || Number.isNaN(Number(value)) ? fallback : Number(value));
const on = (el, type, fn, cleanups, options) => { el.addEventListener(type, fn, options); cleanups.push(() => el.removeEventListener(type, fn, options)); };

function controller(el, { get = () => undefined, set = () => {} } = {}, cleanups = []) {
  el.joinery = { get, set, destroy: () => { for (const undo of cleanups.splice(0)) undo(); delete el.joinery; } };
  return el.joinery;
}

// A native <dialog>: "open" drives showModal()/close(); the close event (Escape, close()) tells the app.
function modal(dialog, cleanups, onClose = () => emit(dialog, "close")) {
  on(dialog, "close", onClose, cleanups);
  return {
    get: key => (key === "open" ? dialog.open : undefined),
    set: (key, value) => {
      if (key !== "open") return;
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
    const hold = createHold({ duration, onChange: s => { el.dataset.state = s; }, onConfirm: () => emit(el, "confirm") });
    c.push(() => hold.destroy());
    on(el, "pointerdown", event => { el.setPointerCapture?.(event.pointerId); hold.start(); }, c);
    for (const type of ["pointerup", "pointercancel", "pointerleave", "blur"]) on(el, type, () => hold.cancel(), c);
    on(el, "keydown", event => { if (HOLD_KEYS.includes(event.key) && !event.repeat) { event.preventDefault(); hold.start(); } }, c);
    on(el, "keyup", event => { if (HOLD_KEYS.includes(event.key)) hold.cancel(); }, c);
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

  ".jn-switch": (el, c) => {
    on(el, "click", () => {
      if (el.getAttribute("aria-disabled") === "true") return;
      const checked = el.getAttribute("aria-checked") !== "true";
      el.setAttribute("aria-checked", String(checked));
      emit(el, "change", checked);
    }, c);
  },

  ".jn-check__input": (el, c) => { on(el, "change", () => emit(el, "change", el.checked), c); },
  ".jn-field__control": (el, c) => { on(el, "input", () => emit(el, "change", el.value), c); },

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

  "dialog.jn-dialog:not(.jn-confirm):not(.jn-sheet):not(.jn-command):not(.jn-drawer)": (el, c) => modal(el, c),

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
    c.push(onPopoverClose(panel, () => emit(el, "close")));
    return {
      get: key => (key === "open" ? isOpen(panel) : undefined),
      set: (key, value) => { if (key === "open") syncPopover(panel, trigger, value); },
    };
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
    let expanded = false;
    const refold = () => {
      if (visible < 0) return;
      const { hidden, count } = folded(options, chosen(), visible, expanded);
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
        emit(el, "change", values);
      } else if (more && event.target.closest(".jn-chips__more")) { expanded = !expanded; refold(); }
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
  },

  ".jn-filterbar--sticky": (el, c) => { c.push(watchStickyHeight(el)); },

  ".jn-command": (el, c) => {
    const input = el.querySelector(".jn-command__input");
    const list = el.querySelector(".jn-command__list");
    const prefix = `${el.id}-`;
    const options = [...list.children];
    const commands = options.map(o => ({
      id: o.dataset.id ?? o.id.slice(prefix.length),
      label: o.querySelector(".jn-command__label").textContent,
      keywords: o.dataset.keywords ? o.dataset.keywords.split(",") : undefined, el: o,
    }));
    let shown = commands, active = 0;
    let empty = el.querySelector(".jn-command__empty");
    const render = () => {
      list.replaceChildren(...shown.map(x => x.el));
      shown.forEach((x, i) => x.el.setAttribute("aria-selected", i === active ? "true" : "false"));
      const current = shown[active];
      current ? input.setAttribute("aria-activedescendant", current.el.id) : input.removeAttribute("aria-activedescendant");
      current?.el.scrollIntoView?.({ block: "nearest" });
      if (!shown.length && !empty) {
        empty = Object.assign(document.createElement("p"), { className: "jn-command__empty", textContent: el.dataset.emptyText ?? "No command found" });
        empty.setAttribute("role", "status");
        list.after(empty);
      }
      if (shown.length && empty) { empty.remove(); empty = null; }
    };
    const run = command => { if (command) { emit(el, "run", command.id); el.close(); } };
    on(input, "input", () => { shown = filterCommands(commands, input.value); active = 0; render(); }, c);
    on(input, "keydown", event => {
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
  ".jn-toast": (el, c) => {
    const plain = el.classList.contains("jn-toast--plain");
    const duration = num(el.dataset.duration, plain ? 4000 : UNDO_DURATION);
    let countdown = null;
    let message = el.querySelector(".jn-toast__message")?.textContent ?? "";
    const undoLabel = el.querySelector(".jn-toast__undo")?.textContent ?? "Undo";
    const close = () => { countdown?.stop(); countdown = null; el.replaceChildren(); };
    const open = () => {
      close();
      const box = Object.assign(document.createElement("div"), { className: "jn-toast__box" });
      const p = Object.assign(document.createElement("p"), { className: "jn-toast__message", textContent: message });
      const undo = Object.assign(document.createElement("button"), { type: "button", className: "jn-toast__undo", textContent: undoLabel });
      undo.addEventListener("click", () => { close(); emit(el, "undo"); });
      box.append(...(plain ? [p] : [p, undo]));
      el.append(box);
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

  ".jn-more": (el, c) => {
    on(el, "click", event => {
      const button = event.target.closest(".jn-button");
      if (button && button.getAttribute("aria-busy") !== "true") emit(el, "more");
    }, c);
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
      controller(el, api, cleanups);
      el.joinery.wired = [...(previous?.wired ?? []), selector];
      done.push(el);
    }
  }
  return { elements: done, destroy: () => { for (const el of done) el.joinery?.destroy(); } };
}
