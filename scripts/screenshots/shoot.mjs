// README screenshots from the demo data (scripts/screenshots/demo.py):
//   node scripts/screenshots/shoot.mjs http://127.0.0.1:8098 docs/screenshots
// Needs playwright (e.g. from tests/a11y: npm ci there, then NODE_PATH=tests/a11y/node_modules).
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const [base = "http://127.0.0.1:8098", dir = "docs/screenshots"] = process.argv.slice(2);
const SHOTS = [
  // file, path, scheme, theme, width, height, element to scroll to
  ["ui-home-light.png", "/", "light", "plain", 1280, 1960],
  ["ui-home-dark.png", "/", "dark", "plain", 1280, 1960],
  ["ui-result.png", "/results/8", "light", "plain", 1100, 1240],
  ["ui-favorites.png", "/favorites", "light", "blue", 1280, 1500],
  ["ui-phone-dark.png", "/", "dark", "blue", 390, 844, "#grid"],
];
const browser = await chromium.launch();
for (const [file, path, scheme, theme, width, height, scrollTo] of SHOTS) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: 2, reducedMotion: "reduce" });
  await page.addInitScript(([s, t]) => localStorage.setItem("unsaid-look", JSON.stringify({ scheme: s, theme: t })), [scheme, theme]);
  await page.goto(base + path);
  await page.waitForTimeout(900);
  await page.evaluate(sel => {
    document.activeElement?.blur();
    if (sel) window.scrollTo(0, document.querySelector(sel).getBoundingClientRect().top + window.scrollY - 16);
  }, scrollTo || null);
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${dir}/${file}` });
  console.log("wrote", file);
  await page.close();
}
await browser.close();
