// The one script a server-rendered page needs: wires every joinery component on the page, and every one
// added later (htmx swaps, fetch + innerHTML), with enhance() from ./enhance.js. Components taken out of
// the page are destroyed, so their listeners (some sit on document) do not outlive them.
//   <script type="module" src="/static/joinery/behaviors/auto.js"></script>
import { enhance } from "./enhance.js";

const wired = root => [root, ...root.querySelectorAll("*")].filter(el => el.joinery);

enhance(document);
new MutationObserver(records => {
  const removed = [];
  for (const record of records) {
    for (const node of record.addedNodes) if (node.nodeType === 1) enhance(node);
    for (const node of record.removedNodes) if (node.nodeType === 1) removed.push(node);
  }
  // A node that is only moved comes back in the same task: look again after it, and destroy only what stayed out.
  if (removed.length) queueMicrotask(() => {
    for (const node of removed) if (!node.isConnected) for (const el of wired(node)) el.joinery?.destroy();
  });
}).observe(document.documentElement, { childList: true, subtree: true });
