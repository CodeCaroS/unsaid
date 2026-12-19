// The one script a server-rendered page needs: wires every joinery component on the page, and every one
// added later (htmx swaps, fetch + innerHTML), with enhance() from ./enhance.js.
//   <script type="module" src="/static/joinery/behaviors/auto.js"></script>
import { enhance } from "./enhance.js";

enhance(document);
new MutationObserver(records => {
  for (const record of records) for (const node of record.addedNodes) if (node.nodeType === 1) enhance(node);
}).observe(document.documentElement, { childList: true, subtree: true });
