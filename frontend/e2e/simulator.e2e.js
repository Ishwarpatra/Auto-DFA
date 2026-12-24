// Browser tests for running a string: the built app with /generate and
// /teaching/explain answered here, so no backend is needed.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { build, preview } from "vite";

const root = fileURLToPath(new URL("..", import.meta.url));
const fixtures = JSON.parse(readFileSync(new URL("./fixtures.json", import.meta.url), "utf8"));
const good = fixtures["contains '01'"];
const explanation = {
  language: "Strings of 0s and 1s that contain \"01\".",
  remember: "How much of \"01\" has been seen.",
  states: good.dfa.states.map((id) => ({ id, kind: "facts", meaning: `what ${id} knows`, accepting: good.dfa.accept_states.includes(id) })),
  arrows: [],
};

let outDir;
let server;
let browser;
let url;

before(async () => {
  outDir = mkdtempSync(join(tmpdir(), "autodfa-run-"));
  await build({ root, logLevel: "error", build: { outDir, emptyOutDir: true } });
  const port = Number(process.env.E2E_RUN_PORT ?? 5252);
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

// The generator with `contains '01'` built. `refusals` explain calls fail first.
async function built({ refusals = 0 } = {}) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  page.setDefaultTimeout(15_000);
  let left = refusals;
  await page.route("**/*", (route) => (route.request().url().startsWith(url) ? route.continue() : route.abort()));
  await page.route("**/generate", (route) => route.fulfill({ json: good }));
  await page.route("**/teaching/explain", (route) => (left-- > 0
    ? route.fulfill({ status: 503, json: { detail: "The server is busy." } })
    : route.fulfill({ json: { dfa: good.dfa, explanation } })));
  await page.goto(`${url}#/app?q=contains%20'01'`);
  await page.getByRole("region", { name: "Run a string" }).waitFor();
  return page;
}

const verdict = (page) => page.locator(".dock .verdict").textContent();
const type = (page, word) => page.getByLabel("String", { exact: true }).fill(word);

test("a string is read to the end, and the keyboard stays on the button used", async () => {
  const page = await built();
  await page.getByText("Check that this is what you meant.").waitFor();
  await type(page, "101");
  const step = page.getByRole("button", { name: "Step" });
  await step.focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press("Enter");
  assert.match(await verdict(page), /Accepted/);
  assert.equal(await step.getAttribute("aria-disabled"), "true");
  assert.ok(await step.evaluate((el) => el === document.activeElement), "focus was lost");
  await type(page, "110");
  for (let i = 0; i < 3; i++) await step.click();
  assert.match(await verdict(page), /Rejected/);
  await page.close();
});

test("a reading that cannot be loaded is said out loud and can be asked for again", async () => {
  const page = await built({ refusals: 1 });
  await page.getByText("Check the machine against your sentence yourself.").waitFor();
  assert.match(await page.locator(".reading").textContent(), /The server is busy/);
  await page.getByRole("button", { name: "Try again" }).click();
  await page.getByText("Check that this is what you meant.").waitFor();
  assert.equal(await page.locator(".reading.is-missing").count(), 0);
  await page.close();
});

test("a verdict already seen cannot be guessed again", async () => {
  const page = await built();
  await type(page, "101");
  await page.getByLabel("Guess first").check();
  await page.getByRole("button", { name: "Yes" }).click();
  const step = page.getByRole("button", { name: "Step" });
  for (let i = 0; i < 3; i++) await step.click();
  assert.match(await verdict(page), /You guessed right/);
  await page.getByRole("button", { name: "Back" }).click();
  await page.getByText("You have seen how this one ends.").waitFor();
  assert.equal(await page.getByRole("button", { name: "Yes" }).count(), 0);
  await page.close();
});

test("a new sentence does not leave the old one in the address", async () => {
  const page = await built();
  await page.getByLabel("Describe a language").fill("ends with 'a'");
  await page.getByRole("button", { name: "Generate DFA" }).click();
  await page.waitForFunction(() => window.location.hash === "#/app");
  await page.close();
});

test("the tape says when it is full", async () => {
  const page = await built();
  await type(page, "0".repeat(45));
  await page.getByText("A string here can be at most 40 symbols.").waitFor();
  await page.close();
});

test("the first link still builds after another sentence was generated", async () => {
  const page = await built();
  await page.getByLabel("Describe a language").fill("ends with 'a'");
  await page.getByRole("button", { name: "Generate DFA" }).click();
  await page.waitForFunction(() => window.location.hash === "#/app");
  await page.evaluate(() => { window.location.hash = "#/app?q=contains%20'01'"; });
  await page.waitForFunction(() => document.querySelector("#dfa-prompt").value === "contains '01'");
  await page.close();
});
