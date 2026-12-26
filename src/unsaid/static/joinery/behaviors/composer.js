// ChatComposer: with a keyboard, Enter sends and Shift+Enter starts a new line. On touch screens, whose
// keyboards have no Shift, Enter starts a new line and the Send button sends, as in phone messengers.
// Nothing is sent while an input method is composing (Japanese, Chinese, Korean), and nothing empty at all.
import { isComposing } from "./keys.js";

/** The trimmed text to send, or null when there is nothing to send. */
export const messageToSend = text => (text?.trim() ? text.trim() : null);

/** True when a keydown in the field should send the message instead of adding a line. */
export const sendsOnKey = (event, touch = coarsePointer()) => !touch && event.key === "Enter" && !event.shiftKey && !event.altKey && !event.ctrlKey && !event.metaKey && !isComposing(event);

/** True when the main pointer is a finger: a phone or tablet without a mouse. */
export const coarsePointer = () => !!globalThis.matchMedia?.("(pointer: coarse)").matches;
