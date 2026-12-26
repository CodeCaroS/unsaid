/**
 * True while an input method editor (IME) is composing text, e.g. Chinese via Pinyin or Japanese
 * kana to kanji. Its Enter, arrow and Escape keys belong to the IME (confirm, choose, cancel a
 * candidate), so handlers that pick, run or close must ignore them. keyCode 229 covers browsers
 * that report the key before isComposing. Works with DOM events and React's synthetic events.
 */
export const isComposing = event => Boolean(event.isComposing || event.nativeEvent?.isComposing || event.keyCode === 229);
