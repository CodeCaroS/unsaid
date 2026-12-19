// Copy to the clipboard. copyText resolves to true when the text is on the clipboard and to false when the
// browser refused (no permission, no secure context, no clipboard API): then the user is told how to copy
// by hand. The confirmation goes away after COPIED_MS; the failure stays until the next try.
export const COPY_TEXTS = { label: "Copy", copied: "Copied", failed: "Could not copy. Select the text and press Ctrl+C." };
export const COPIED_MS = 2000;

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(String(text));
    return true;
  } catch {
    return false;
  }
}
