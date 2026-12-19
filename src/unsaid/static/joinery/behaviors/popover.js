// Popover: the app's open state drives showPopover()/hidePopover(). showPopover({ source }) names the
// button as the invoker, so the browser anchors the panel to it and gives focus back on close, as it does
// for a click on the popovertarget button. Browsers without the option ignore it.
export const isOpen = panel => panel.matches(":popover-open");

export function syncPopover(panel, trigger, open) {
  if (!panel?.showPopover) return;
  if (open && !isOpen(panel)) panel.showPopover({ source: trigger });
  if (!open && isOpen(panel)) panel.hidePopover();
}

// Calls onClose when the panel closes: Escape, a click beside it, the button, or hidePopover().
export function onPopoverClose(panel, onClose) {
  const listener = event => { if (event.newState === "closed") onClose(); };
  panel.addEventListener("toggle", listener);
  return () => panel.removeEventListener("toggle", listener);
}
