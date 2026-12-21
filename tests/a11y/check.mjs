// Accessibility check: axe-core (WCAG 2.2 A/AA rules) on every page, in every look, plus a few things axe can't see.
//   node tests/a11y/check.mjs http://127.0.0.1:8099
// Needs `npm install` in this folder (playwright, axe-core) and a running unsaid-web with tests/a11y/seed.py data.
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const axeSource = require("fs").readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");

const base = process.argv[2] || "http://127.0.0.1:8099";
const PAGES = ["/", "/favorites", "/results/1", "/results/3"];
// Every joinery theme unsaid offers, light and dark
const LOOKS = ["plain", "blue", "contrast", "csv", "pencil"].flatMap(t => [["light", t], ["dark", t]]);
let failed = 0;
const fail = (where, msg) => { failed++; console.log(`✗ ${where}: ${msg}`); };

const browser = await chromium.launch();
for (const [mode, theme] of LOOKS) {
  for (const path of PAGES) {
    const where = `${path} (${mode}, ${theme})`;
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, bypassCSP: true });  // only so axe can be injected
    await page.addInitScript(([m, t]) => { localStorage.setItem("unsaid-look", JSON.stringify({ scheme: m, theme: t })); }, [mode, theme]);
    await page.goto(base + path); await page.waitForTimeout(500);
    await page.addScriptTag({ content: axeSource });
    const r = await page.evaluate(() => axe.run(document, {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"] } }));
    for (const v of r.violations) fail(where, `${v.id} (${v.impact}): ${v.help} → ${v.nodes.slice(0, 3).map(n => n.target.join(" ")).join(", ")}`);
    await page.close();
  }
}
// Reflow: no sideways scrolling at 320 px (WCAG 1.4.10)
for (const path of PAGES) {
  const page = await browser.newPage({ viewport: { width: 320, height: 700 } });
  await page.goto(base + path); await page.waitForTimeout(400);
  const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  if (over > 1) fail(`${path} at 320 px`, `scrolls sideways by ${over} px`);
  // Target size: every control at least 24 × 24 px or with room around it (WCAG 2.5.8, simplified: size only)
  const small = await page.evaluate(() => [...document.querySelectorAll("button, a, input, select, summary, [tabindex]")]
    // links inside a sentence and inputs inside their (larger) label are exempt, and so is a card's title
    // link, whose ::after covers the whole card
    .filter(e => e.offsetParent !== null && !e.closest("p, label") && !e.matches(".jn-card__link"))
    .map(e => [e, e.getBoundingClientRect()]).filter(([, b]) => b.width && (b.width < 24 || b.height < 24))
    .map(([e, b]) => `${e.tagName.toLowerCase()}${e.className ? "." + String(e.className).split(" ")[0] : ""} "${(e.textContent || "").trim().slice(0, 20)}" ${Math.round(b.width)}×${Math.round(b.height)}`));
  for (const s of small) fail(`${path} target`, s);
  // Keyboard: the first Tab lands on the skip link
  await page.keyboard.press("Tab");
  const first = await page.evaluate(() => document.activeElement?.className);
  if (!String(first).includes("skip")) fail(`${path} keyboard`, `first Tab goes to "${first}", not the skip link`);
  await page.close();
}
// Removing a queue entry (#39): the row goes away at once and the keyboard stays on the page.
// Runs last because it changes the seeded queue.
{
  const page = await browser.newPage();
  await page.goto(base + "/"); await page.waitForTimeout(500);
  const failedRows = () => page.locator("section[aria-labelledby=group-failed] li").count();
  const before = await failedRows();
  if (!before) fail("/ remove", "the seed has no failed entry to remove");
  else {
    await page.locator("section[aria-labelledby=group-failed] button", { hasText: "Remove" }).first().click();
    await page.locator("button", { hasText: "Yes, remove" }).click();
    await page.waitForTimeout(1000);
    if (await failedRows() !== before - 1) fail("/ remove", "the removed entry is still shown");
    if (await page.locator("[data-confirm]").count()) fail("/ remove", 'the "Remove?" question stays open');
    const focus = await page.evaluate(() => document.activeElement?.tagName);
    if (focus === "BODY") fail("/ remove", "focus falls back to the page after removing");
  }
  await page.close();
}
await browser.close();
console.log(failed ? `\n${failed} problems` : "No accessibility problems found");
process.exit(failed ? 1 : 0);
