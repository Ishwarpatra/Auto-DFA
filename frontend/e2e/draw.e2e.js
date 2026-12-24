// Browser tests for the drawing screen: the built app with every other request refused,
// since drawing needs no backend.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { build, preview } from "vite";

const root = fileURLToPath(new URL("..", import.meta.url));

let outDir;
let server;
let browser;
let url;

before(async () => {
  outDir = mkdtempSync(join(tmpdir(), "autodfa-draw-"));
  await build({ root, logLevel: "error", build: { outDir, emptyOutDir: true } });
  const port = Number(process.env.E2E_DRAW_PORT ?? 5258);
  server = await preview({ root, logLevel: "error", build: { outDir }, preview: { port, strictPort: true, host: "127.0.0.1" } });
  url = `http://127.0.0.1:${port}/`;
  for (const channel of process.env.E2E_BROWSER_CHANNEL ? [process.env.E2E_BROWSER_CHANNEL] : ["chrome", "msedge"]) {
    browser = await chromium.launch({ channel }).catch(() => undefined);
    if (browser) break;
  }
  assert.ok(browser, "No installed browser could be started.");
}, { timeout: 120_000 });

after(async () => {
  await browser?.close();
  await server?.close();
  if (outDir) rmSync(outDir, { recursive: true, force: true });
});

async function open(viewport = { width: 1280, height: 800 }) {
  const page = await browser.newPage({ viewport });
  page.setDefaultTimeout(15_000);
  page.problems = [];
  page.on("pageerror", (error) => page.problems.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") page.problems.push(message.text()); });
  page.on("request", (request) => { if (!request.url().startsWith(url)) page.problems.push(`request to ${request.url()}`); });
  await page.goto(`${url}#/draw`);
  await page.locator(".board-svg").waitFor();
  return page;
}

const button = (page, name) => page.getByRole("button", { name, exact: true });
const state = (page, id) => page.locator(`.board-state[aria-label^="State ${id}"]`);
const status = (page) => page.locator(".view-bar .status").textContent();
const names = (page, selector) => page.locator(selector).evaluateAll((all) => all.map((el) => el.getAttribute("aria-label")));

async function middle(page, id) {
  const box = await state(page, id).locator("circle").first().boundingBox();
  return [box.x + box.width / 2, box.y + box.height / 2];
}

async function drag(page, from, to) {
  await page.mouse.move(...from);
  await page.mouse.down();
  await page.mouse.move(...to, { steps: 8 });
  await page.mouse.up();
}

async function runToEnd(page) {
  for (let i = 0; i < 25; i++) await button(page, "Step").click();
  return page.locator(".run-verdict").textContent();
}

test("a machine drawn from a blank page runs words", async () => {
  const page = await open();
  await button(page, "New page").click();
  assert.equal(await status(page), "Blank page");
  const sheet = await page.locator(".board-svg").boundingBox();
  await page.mouse.click(sheet.x + 220, sheet.y + 220);
  await page.mouse.click(sheet.x + 480, sheet.y + 220);
  assert.equal(await page.locator(".board-state").count(), 2);

  await drag(page, await middle(page, "q0"), await middle(page, "q1"));
  await page.getByRole("dialog", { name: "Arrow from q0 to q1" }).getByRole("button", { name: "1", exact: true }).click();
  await page.keyboard.press("Escape");
  await state(page, "q0").focus();
  await page.keyboard.press("Enter");
  await button(page, "Loop").click();
  await page.getByRole("dialog").getByRole("button", { name: "0", exact: true }).click();
  await button(page, "Done").click();
  await state(page, "q1").focus();
  await page.keyboard.press("Enter");
  await button(page, "Accept").click();
  assert.equal(await status(page), "q1 still needs an arrow for 0");
  await state(page, "q1").focus();
  await page.keyboard.press("Enter");
  await button(page, "Loop").click();
  await button(page, "all").click();
  await page.keyboard.press("Escape");

  assert.equal(await status(page), "Smallest DFA ✓");
  // the word of the example that was on screen is still there: 1001
  assert.equal(await runToEnd(page), "Accepted ✓");
  await button(page, "Word tree").click();
  assert.equal(await page.locator(".tree-node").count(), 5);
  assert.deepEqual(page.problems, []);
  await page.close();
});

test("kinds convert, the DFA shrinks, and symbols stay in step", async () => {
  const page = await open();
  await button(page, "one that can shrink").click();
  assert.match(await status(page), /^Can shrink: /);
  await button(page, "Make it smallest").click();
  assert.equal(await page.locator(".board-state").count(), 2);

  await button(page, "NFA").click();
  await button(page, "1 is third from the end").click();
  await button(page, "Turn into DFA").click();
  assert.equal(await page.locator(".board-state").count(), 8);
  assert.equal(await runToEnd(page), "Accepted ✓");

  await button(page, "PDA").click();
  await button(page, "some 0s, then as many 1s").click();
  assert.equal(await runToEnd(page), "Accepted ✓");
  await button(page, "Turing").click();
  await button(page, "some 0s, then as many 1s").click();
  assert.equal(await runToEnd(page), "Accepted ✓");

  await button(page, "DFA").click();
  await button(page, "contains 01").click();
  await page.getByRole("textbox", { name: /^Symbol 1, 0\./ }).press("a");
  assert.deepEqual(await names(page, ".board-label"), [
    "Arrow from q0 to q0 reading 1",
    "Arrow from q0 to q1 reading a",
    "Arrow from q1 to q1 reading a",
    "Arrow from q1 to q2 reading 1",
    "Arrow from q2 to q2 reading 1, a",
  ]);
  assert.equal(await runToEnd(page), "Accepted ✓");
  await button(page, "Remove symbol 1").click();
  assert.equal(await page.locator(".board-label").count(), 3);
  await button(page, "Undo").click();
  assert.equal(await page.locator(".board-label").count(), 5);
  assert.deepEqual(page.problems, []);
  await page.close();
});

test("on a phone nothing scrolls sideways and the arrow box stays on screen", async () => {
  const page = await open({ width: 375, height: 812 });
  await button(page, "PDA").click();
  await page.locator(".board-label").first().click();
  const box = await page.getByRole("dialog").boundingBox();
  assert.ok(box.x >= 0 && box.y >= 0 && box.x + box.width <= 375 && box.y + box.height <= 812, JSON.stringify(box));
  await page.keyboard.press("Escape");
  assert.equal(await page.getByRole("dialog").count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), 0);
  const small = await page.locator(".draw button, .draw a[href], .draw input, .draw [role=button]").evaluateAll((all) => all
    .map((el) => [el.getAttribute("aria-label") ?? el.textContent, el.getBoundingClientRect()])
    .filter(([, r]) => r.width && (r.width < 43.5 || r.height < 43.5))
    .map(([name, r]) => `${name} ${Math.round(r.width)}x${Math.round(r.height)}`));
  assert.deepEqual(small, []);
  assert.deepEqual(page.problems, []);
  await page.close();
});

test("a sentence's machine can be drawn on", async () => {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  page.setDefaultTimeout(15_000);
  const dfa = {
    states: ["q0", "q1"], alphabet: ["a", "b"], start_state: "q0", accept_states: ["q1"],
    transitions: { q0: { a: "q1", b: "q0" }, q1: { a: "q1", b: "q0" } },
  };
  await page.route("**/*", (route) => (route.request().url().startsWith(url) ? route.continue() : route.abort()));
  await page.route("**/generate", (route) => route.fulfill({ json: { valid: true, dfa, message: "PASS" } }));
  await page.route("**/teaching/explain", (route) => route.fulfill({ status: 503, json: { detail: "busy" } }));
  await page.goto(`${url}#/app?q=ends%20with%20a`);
  await button(page, "Word tree").click();
  assert.ok(await page.locator(".tree-node").count() > 0);
  await button(page, "Draw on it").click();
  await page.locator(".board-svg").waitFor();
  assert.equal(await page.locator(".board-state").count(), 2);
  assert.deepEqual(await page.locator(".symbols input").evaluateAll((all) => all.map((el) => el.value)), ["a", "b"]);
  assert.equal(await runToEnd(page), "Accepted ✓");
  await page.close();
});
