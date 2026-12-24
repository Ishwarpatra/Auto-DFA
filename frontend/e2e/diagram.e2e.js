// Browser tests: nothing of a result may be cut off. They build the app, serve it,
// and answer POST /generate with real backend output from fixtures.json, so no
// backend is needed.
//
// Uses a browser already on the machine (Chrome, else Edge); nothing is
// downloaded. Environment: E2E_PORT (default 5240), E2E_BROWSER_CHANNEL.
import { after, before, describe, test } from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { build, preview } from "vite";
import { drawingBlocker, groupEdges } from "../src/diagramLayout.js";
import { findCutOff } from "./findCutOff.js";
import { readDrawing } from "./readDrawing.js";

const root = fileURLToPath(new URL("..", import.meta.url));
const artifacts = fileURLToPath(new URL("./artifacts/", import.meta.url));
const fixtures = JSON.parse(readFileSync(new URL("./fixtures.json", import.meta.url), "utf8"));
const good = fixtures["contains '01'"];
const ANSWERS = {
  ...fixtures,
  "a result that failed validation": {
    valid: false,
    dfa: good.dfa,
    message: `FAIL: ${"'0101010101' -> Got False, Expected True. ".repeat(12)}`,
  },
};

const VIEWPORTS = {
  "full HD": { width: 1920, height: 1080 },
  laptop: { width: 1280, height: 800 },
  "small laptop": { width: 1024, height: 768 },
  "small window": { width: 800, height: 600 },
  tablet: { width: 768, height: 1024 },
  phone: { width: 375, height: 667 },
};

let outDir;
let server;
let browser;
let url;

async function launch() {
  const wanted = process.env.E2E_BROWSER_CHANNEL;
  const failures = [];
  for (const channel of wanted ? [wanted] : ["chrome", "msedge"]) {
    try {
      return await chromium.launch({ channel });
    } catch (error) {
      failures.push(`${channel}: ${error.message.split("\n")[0]}`);
    }
  }
  // Failing, not skipping: a skipped check would look like a passing one.
  throw new Error(`No installed browser could be started.\n${failures.join("\n")}`);
}

before(async () => {
  outDir = mkdtempSync(join(tmpdir(), "autodfa-e2e-"));
  await build({ root, logLevel: "error", build: { outDir, emptyOutDir: true } });
  const port = Number(process.env.E2E_PORT ?? 5240);
  server = await preview({
    root, logLevel: "error", build: { outDir }, preview: { port, strictPort: true, host: "127.0.0.1" },
  });
  url = `http://127.0.0.1:${port}/`;
  browser = await launch();
}, { timeout: 120_000 });

after(async () => {
  await browser?.close();
  await server?.close();
  if (outDir) rmSync(outDir, { recursive: true, force: true });
});

async function openPage(viewport) {
  const page = await browser.newPage({ viewport });
  page.setDefaultTimeout(15_000);
  // The page may talk to this server only; /generate is answered from the fixtures.
  await page.route("**/*", (route) => (route.request().url().startsWith(url) ? route.continue() : route.abort()));
  await page.route("**/generate", (route) => {
    const answer = ANSWERS[route.request().postDataJSON().prompt];
    return answer
      ? route.fulfill({ json: answer })
      : route.fulfill({ status: 400, json: { detail: { error: "no fixture for this prompt" } } });
  });
  return page;
}

// Waits until the layout has stopped changing (it follows the canvas size).
async function settle(page) {
  await page.waitForFunction(() => {
    const boxes = [".canvas-frame", ".dfa-info", ".zoom-controls"]
      .map((s) => JSON.stringify(document.querySelector(s)?.getBoundingClientRect() ?? null));
    const svg = document.querySelector("svg.dfa-svg");
    if (svg && !svg.querySelector("g.dfa-state")) return false;
    const now = [...boxes, svg?.getAttribute("viewBox"), window.scrollY, window.innerWidth].join();
    const same = window.__before === now ? window.__same + 1 : 0;
    window.__before = now;
    window.__same = same;
    return same >= 3;
  }, null, { polling: "raf" });
}

async function show(page, prompt) {
  await page.goto(`${url}#/app`);
  // The address may not change from the last call, so load the page afresh.
  await page.reload();
  await page.fill("#dfa-prompt", prompt);
  await page.click(".generate-btn");
  await page.waitForSelector(".dfa-info");
  await settle(page);
}

async function assertAllVisible(page, label) {
  const problems = await page.evaluate(findCutOff);
  if (problems.length) {
    mkdirSync(artifacts, { recursive: true });
    await page.screenshot({ path: join(artifacts, `${label.replace(/[^\w]+/g, "-")}.png`) });
  }
  assert.deepEqual(problems.slice(0, 8), [], label);
}

async function assertDrawnCompletely(page, { dfa }) {
  const count = (selector) => page.locator(selector).count();
  const arrows = groupEdges(dfa.transitions).length;
  assert.equal(await count("svg.dfa-svg g.dfa-state"), dfa.states.length, "states drawn");
  assert.equal(await count("svg.dfa-svg g.dfa-arrow"), arrows, "arrows drawn");
  assert.equal(await count("svg.dfa-svg g.dfa-label"), arrows, "labels drawn");
}

for (const [viewportName, size] of Object.entries(VIEWPORTS)) {
  describe(`${viewportName} (${size.width}x${size.height})`, () => {
    let page;
    before(async () => { page = await openPage(size); });
    after(async () => { await page?.close(); });

    for (const [prompt, answer] of Object.entries(ANSWERS)) {
      test(`nothing is cut off: ${prompt}`, { timeout: 30_000 }, async () => {
        await show(page, prompt);
        const blocker = drawingBlocker(answer);
        if (blocker) assert.equal(await page.locator("svg.dfa-svg").count(), 0, "must not be drawn");
        else await assertDrawnCompletely(page, answer);
        await assertAllVisible(page, `${viewportName} ${prompt}`);
      });
    }
  });
}

// What the screen should show, worked out from the fixture without the app's code.
function expectedDrawing({ states, start_state, accept_states, transitions }) {
  const arrows = {};
  for (const from of states) {
    for (const [symbol, to] of Object.entries(transitions[from] ?? {})) (arrows[`${from} to ${to}`] ??= []).push(symbol);
  }
  for (const symbols of Object.values(arrows)) symbols.sort();
  return {
    start: start_state,
    rings: Object.fromEntries(states.map((s) => [s, accept_states.includes(s) ? 2 : 1])),
    arrows,
  };
}

// Both a wide and a narrow screen: they lay the diagram out differently.
for (const viewportName of ["full HD", "phone"]) {
  describe(`the drawing matches the DFA, ${viewportName}`, () => {
    let page;
    before(async () => { page = await openPage(VIEWPORTS[viewportName]); });
    after(async () => { await page?.close(); });

    for (const [prompt, answer] of Object.entries(ANSWERS)) {
      if (drawingBlocker(answer)) continue;
      test(`states, accept rings, arrows, heads and labels: ${prompt}`, { timeout: 30_000 }, async () => {
        await show(page, prompt);
        const seen = await page.evaluate(readDrawing);
        const want = expectedDrawing(answer.dfa);

        assert.deepEqual(Object.fromEntries(seen.states.map((s) => [s.name, s.circles])), want.rings,
          "a state has one circle, an accept state two");
        assert.ok(seen.states.every((s) => s.nested), "an accept ring is not inside its state");
        assert.deepEqual(seen.strayLabels, [], "labels that sit on no arrow");
        const pairs = seen.arrows.map((a) => `${a.from} to ${a.to}`);
        assert.equal(new Set(pairs).size, pairs.length, "two arrows join the same states the same way");
        assert.deepEqual(Object.fromEntries(seen.arrows.map((a, i) => [pairs[i], [...a.symbols].sort()])), want.arrows,
          "arrows (by where their ends are) and the symbols on them");
        assert.deepEqual(pairs.filter((_, i) => !seen.arrows[i].head), [], "arrows without a head");
        assert.deepEqual(seen.start, { to: want.start, head: true }, "the start arrow");
      });
    }
  });
}

// Where the middle of the drawing is on screen, and how wide the drawing is.
const drawingOnScreen = (page) => page.evaluate(() => {
  const box = document.querySelector("svg.dfa-svg > g").getBoundingClientRect();
  return { x: box.left + box.width / 2, y: box.top + box.height / 2, width: box.width };
});

describe("zoom keeps the middle of the diagram where it is", () => {
  const CONTROLS = {
    buttons: [(page) => page.click('[aria-label="Zoom in"]'), (page) => page.click('[aria-label="Zoom out"]')],
    keyboard: [(page) => page.press("svg.dfa-svg", "+"), (page) => page.press("svg.dfa-svg", "-")],
    wheel: [
      async (page) => { await page.hover("svg.dfa-svg", { position: { x: 20, y: 20 } }); await page.mouse.wheel(0, -100); },
      async (page) => { await page.hover("svg.dfa-svg", { position: { x: 20, y: 20 } }); await page.mouse.wheel(0, 100); },
    ],
  };
  let page;
  before(async () => { page = await openPage(VIEWPORTS.laptop); });
  after(async () => { await page?.close(); });

  for (const [control, [zoomIn, zoomOut]] of Object.entries(CONTROLS)) {
    test(`with the ${control}`, { timeout: 30_000 }, async () => {
      await show(page, "divisible by 5");
      const home = await drawingOnScreen(page);
      const zoomTo = async (step, times) => {
        for (let i = 0; i < times; i++) { await step(page); await settle(page); }
        const now = await drawingOnScreen(page);
        assert.ok(Math.hypot(now.x - home.x, now.y - home.y) <= 6,
          `the middle moved from ${home.x.toFixed(0)},${home.y.toFixed(0)} to ${now.x.toFixed(0)},${now.y.toFixed(0)}`);
        return now.width;
      };
      assert.ok(await zoomTo(zoomIn, 3) > home.width * 1.5, "zooming in did not enlarge it");
      assert.ok(await zoomTo(zoomOut, 6) < home.width * 0.7, "zooming out did not shrink it");
    });
  }
});

describe("after the first drawing", () => {
  let page;
  before(async () => { page = await openPage(VIEWPORTS["full HD"]); });
  after(async () => { await page?.close(); });

  test("the diagram is fitted again when the window is resized", { timeout: 60_000 }, async () => {
    await page.setViewportSize(VIEWPORTS["full HD"]);
    await show(page, "divisible by 7");
    for (const name of ["small window", "phone", "laptop"]) {
      await page.setViewportSize(VIEWPORTS[name]);
      await settle(page);
      await assertAllVisible(page, `resized to ${name}`);
    }
  });

  test("reset brings everything back after zooming and dragging", { timeout: 30_000 }, async () => {
    await page.setViewportSize(VIEWPORTS.laptop);
    await show(page, "divisible by 5");
    for (let i = 0; i < 4; i++) await page.click('[aria-label="Zoom in"]');
    const box = await page.locator("svg.dfa-svg").boundingBox();
    await page.mouse.move(box.x + 30, box.y + 30);
    await page.mouse.down();
    await page.mouse.move(box.x + 500, box.y + 400, { steps: 5 });
    await page.mouse.up();
    await settle(page);
    assert.notDeepEqual(await page.evaluate(findCutOff), [], "zooming in this far should push something out of view");
    await page.click('[aria-label="Reset zoom"]');
    await settle(page);
    await assertAllVisible(page, "after reset");
  });

  // The checks above only mean something if they can fail.
  test("the check notices a diagram that is cut off or covered", { timeout: 30_000 }, async () => {
    await page.setViewportSize(VIEWPORTS.laptop);
    await show(page, "divisible by 5");
    assert.deepEqual(await page.evaluate(findCutOff), []);

    await page.evaluate(() => {
      const svg = document.querySelector("svg.dfa-svg");
      const [x, y, width, height] = svg.getAttribute("viewBox").split(" ").map(Number);
      svg.setAttribute("viewBox", `${x + width / 3} ${y} ${width} ${height}`);
    });
    assert.match((await page.evaluate(findCutOff)).join("; "), /is cut off/);

    await show(page, "divisible by 5");
    await page.evaluate(() => {
      const panel = document.querySelector(".dfa-info");
      panel.style.right = "45%";
      panel.style.top = "40%";
    });
    assert.match((await page.evaluate(findCutOff)).join("; "), /under the properties panel/);

    await show(page, "divisible by 5");
    await page.evaluate(() => { document.querySelector(".canvas-frame").style.maxHeight = "220px"; });
    await page.evaluate(() => new Promise((done) => requestAnimationFrame(done)));
    await page.evaluate(() => { document.querySelector("svg.dfa-svg").style.height = "900px"; });
    assert.match((await page.evaluate(findCutOff)).join("; "), /is cut off/);
  });
});

describe("a DFA too large to draw can be downloaded", () => {
  const { dfa } = fixtures["divisible by 31"];
  let page;
  before(async () => { page = await openPage(VIEWPORTS.laptop); });
  after(async () => { await page?.close(); });

  const download = async (button) => {
    await show(page, "divisible by 31");
    const [file] = await Promise.all([page.waitForEvent("download"), page.click(`text=${button}`)]);
    return { name: file.suggestedFilename(), text: readFileSync(await file.path(), "utf8") };
  };

  test("as a picture with every state and arrow", { timeout: 60_000 }, async () => {
    const { name, text } = await download("Download the diagram");
    assert.equal(name, "dfa-31-states.svg");
    const found = await page.evaluate((source) => {
      const svg = new DOMParser().parseFromString(source, "image/svg+xml").documentElement;
      return {
        root: svg.tagName,
        size: [Number(svg.getAttribute("width")), Number(svg.getAttribute("height"))],
        states: svg.querySelectorAll("g.dfa-state").length,
        arrows: svg.querySelectorAll("g.dfa-arrow").length,
        markers: svg.querySelectorAll("marker#arrow").length,
      };
    }, text);
    assert.equal(found.root, "svg", "the file is not a readable picture");
    assert.ok(found.size.every((side) => side > 100), `size ${found.size}`);
    assert.deepEqual([found.states, found.arrows, found.markers], [dfa.states.length, groupEdges(dfa.transitions).length, 1]);
  });

  test("as a table with one row for each state", { timeout: 30_000 }, async () => {
    const { name, text } = await download("Download the table");
    assert.equal(name, "dfa-31-states.csv");
    assert.equal(text.trim().split("\r\n").length, dfa.states.length + 1);
  });
});
