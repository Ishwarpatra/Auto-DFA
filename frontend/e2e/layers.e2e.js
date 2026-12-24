// Browser tests for the layer view. They build its preview page (layers.html),
// which the production build leaves out, and serve it. The view calls no server.
//
// Uses a browser already on the machine (Chrome, else Edge); nothing is
// downloaded. Environment: E2E_LAYERS_PORT (default 5246), E2E_BROWSER_CHANNEL.
import { after, before, describe, test } from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright-core";
import { build, preview } from "vite";
import { groupEdges } from "../src/diagramLayout.js";

const root = fileURLToPath(new URL("..", import.meta.url));
const json = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const content = json("../src/layers/layers.json");
const examples = json("../src/layers/examples.json");

const VIEWPORTS = { desktop: { width: 1280, height: 800 }, phone: { width: 375, height: 667 } };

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
  throw new Error(`No installed browser could be started.\n${failures.join("\n")}`);
}

before(async () => {
  outDir = mkdtempSync(join(tmpdir(), "autodfa-layers-"));
  await build({
    root, logLevel: "error",
    build: { outDir, emptyOutDir: true, rollupOptions: { input: join(root, "layers.html") } },
  });
  const port = Number(process.env.E2E_LAYERS_PORT ?? 5246);
  server = await preview({
    root, logLevel: "error", build: { outDir }, preview: { port, strictPort: true, host: "127.0.0.1" },
  });
  url = `http://127.0.0.1:${port}/layers.html`;
  browser = await launch();
}, { timeout: 120_000 });

after(async () => {
  await browser?.close();
  await server?.close();
  if (outDir) rmSync(outDir, { recursive: true, force: true });
});

async function openPage(viewport, query = "") {
  const page = await browser.newPage({ viewport });
  page.setDefaultTimeout(15_000);
  page.problems = [];
  page.on("pageerror", (error) => page.problems.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") page.problems.push(message.text()); });
  page.on("request", (request) => {
    if (!request.url().startsWith(new URL(url).origin)) page.problems.push(`request to ${request.url()}`);
  });
  await page.goto(url + query);
  await page.waitForSelector(".layer-view");
  return page;
}

// What of the open diagram is outside its box or under the zoom buttons.
function findHidden() {
  const frame = document.querySelector(".layer-diagram").getBoundingClientRect();
  const buttons = document.querySelector(".layer-diagram .zoom-controls").getBoundingClientRect();
  const problems = [];
  const check = (r, what) => {
    if (r.left < frame.left - 1 || r.right > frame.right + 1 || r.top < frame.top - 1 || r.bottom > frame.bottom + 1) {
      problems.push(`${what} is cut off`);
    } else if (r.left < buttons.right - 1 && r.right > buttons.left + 1 && r.top < buttons.bottom - 1 && r.bottom > buttons.top + 1) {
      problems.push(`${what} is under the zoom buttons`);
    }
  };
  const svg = document.querySelector("svg.dfa-svg");
  for (const el of svg.querySelectorAll("g.dfa-state circle:first-child, g.dfa-label rect, g.dfa-item > line, g.dfa-item > text")) {
    check(el.getBoundingClientRect(), `${el.tagName} ${el.parentElement.textContent}`);
  }
  for (const path of svg.querySelectorAll("path.dfa-edge")) {
    const toScreen = path.getScreenCTM();
    const length = path.getTotalLength();
    for (let at = 0; at <= length; at += 4) {
      const p = path.getPointAtLength(at).matrixTransform(toScreen);
      check({ left: p.x, right: p.x, top: p.y, bottom: p.y }, path.parentElement.getAttribute("aria-label"));
    }
  }
  return [...new Set(problems)];
}

const sidewaysOverflow = () => [document.documentElement, ...document.querySelectorAll(".layer-view, .layer-scroll")]
  .filter((el) => el.scrollWidth > el.clientWidth + 1)
  .map((el) => `${el.tagName}.${el.className} is ${el.scrollWidth} wide in ${el.clientWidth}`);

async function drawn(page, { dfa }) {
  await page.waitForSelector("svg.dfa-svg g.dfa-state");
  // The layout follows the canvas size: wait for it to stop changing.
  await page.waitForFunction(() => {
    const now = document.querySelector("svg.dfa-svg").getAttribute("viewBox");
    const same = window.__before === now ? window.__same + 1 : 0;
    window.__before = now;
    window.__same = same;
    return same >= 3;
  }, null, { polling: "raf" });
  const count = (selector) => page.locator(selector).count();
  const arrows = groupEdges(dfa.transitions).length;
  assert.equal(await count("svg.dfa-svg g.dfa-state"), dfa.states.length, "states drawn");
  assert.equal(await count("svg.dfa-svg g.dfa-arrow"), arrows, "arrows drawn");
  assert.equal(await count("svg.dfa-svg g.dfa-label"), arrows, "labels drawn");
}

for (const [name, viewport] of Object.entries(VIEWPORTS)) {
  describe(`${name} (${viewport.width}x${viewport.height})`, () => {
    let page;
    before(async () => { page = await openPage(viewport); });
    after(async () => { await page?.close(); });

    for (const layer of content.layers) {
      test(`every item of "${layer.title}" opens its example or says it is coming later`, { timeout: 60_000 }, async () => {
        await page.click(`[data-layer="${layer.id}"]`);
        assert.equal(await page.locator(".layer-panel h3").count(), 0, "a new layer starts with nothing open");
        for (const item of content.items.filter((one) => one.layer === layer.id)) {
          await page.click(`[data-item="${item.id}"]`);
          assert.equal(await page.textContent(".layer-panel h3"), item.title);
          assert.equal(await page.getAttribute(`[data-item="${item.id}"]`, "aria-pressed"), "true");
          if (item.example) {
            await drawn(page, examples[item.example]);
            await page.locator(".layer-diagram").scrollIntoViewIfNeeded();
            assert.deepEqual(await page.evaluate(findHidden), [], item.id);
            assert.equal(await page.textContent(".layer-grammar"), examples[item.example].grammar);
          } else {
            assert.match(await page.textContent(".layer-panel"), /coming later/);
            assert.equal(await page.locator("svg.dfa-svg").count(), 0);
          }
          assert.deepEqual(await page.evaluate(sidewaysOverflow), [], item.id);
        }
        assert.deepEqual(page.problems, []);
      });
    }

    test("each language class is drawn inside the next larger one", async () => {
      await page.click('[data-layer="classes"]');
      const boxes = await page.locator(".layer-box").evaluateAll((all) => all.map((el) => el.getBoundingClientRect().toJSON()));
      assert.equal(boxes.length, 4);
      for (let i = 1; i < boxes.length; i++) {
        const [outer, inner] = [boxes[i - 1], boxes[i]];
        assert.ok(inner.left > outer.left && inner.right < outer.right && inner.top > outer.top && inner.bottom < outer.bottom,
          `box ${i} is not inside box ${i - 1}`);
      }
    });

    test("the details are beside the list on a wide screen, and scrolled to on a phone", async () => {
      await page.click('[data-layer="compiler"]');
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.click('[data-item="lexical"]');
      const [list, panel] = await Promise.all(
        [".layer-body > div", ".layer-panel"].map((selector) => page.locator(selector).boundingBox()));
      if (name === "desktop") assert.ok(panel.x >= list.x + list.width, "beside");
      else {
        assert.ok(panel.y >= list.y + list.height, "below");
        assert.ok(panel.y >= -1 && panel.y < viewport.height / 2, `the details start at ${panel.y}`);
      }
    });
  });
}

describe("working the view", () => {
  let page;
  before(async () => { page = await openPage(VIEWPORTS.desktop, "?item=lexical"); });
  after(async () => { await page?.close(); });

  test("it opens on the item the host asks for, and marks the text unreviewed", async () => {
    assert.equal(await page.textContent(".layer-panel h3"), "1. Lexical analysis");
    assert.equal(await page.getAttribute('[data-layer="compiler"]', "aria-pressed"), "true");
    assert.match(await page.textContent(".layer-review"), /Not yet checked by a teacher/);
  });

  test("the example can be traced, zoomed and sent to the generator", async () => {
    await drawn(page, examples["toy-name"]);
    await page.hover("svg.dfa-svg g.dfa-state");
    assert.ok(await page.locator("svg.dfa-svg .is-dim").count() > 0, "tracing fades the rest");
    const before = await page.getAttribute("svg.dfa-svg", "viewBox");
    await page.click('.layer-diagram [aria-label="Zoom in"]');
    assert.notEqual(await page.getAttribute("svg.dfa-svg", "viewBox"), before);
    // The "nothing is hidden" check above only means something if it can fail.
    for (let i = 0; i < 4; i++) await page.click('.layer-diagram [aria-label="Zoom in"]');
    assert.match((await page.evaluate(findHidden)).join("; "), /is cut off/);
    await page.click("text=Open in generator");
    assert.equal(await page.title(), `Open in generator: ${examples["toy-name"].prompt}`);
    assert.deepEqual(page.problems, []);
  });

  test("another example starts at the default view", async () => {
    await page.click('[data-layer="grammars"]');
    await page.click('[data-item="type3-machine"]');
    await drawn(page, examples["contains-01"]);
    const home = await page.getAttribute("svg.dfa-svg", "viewBox");
    await page.click('.layer-diagram [aria-label="Zoom in"]');
    await page.click('[data-layer="conversions"]');
    await page.click('[data-item="dfa-grammar"]');
    await drawn(page, examples["contains-01"]);
    assert.equal(await page.getAttribute("svg.dfa-svg", "viewBox"), home);
  });

  test("an item can be opened from the keyboard", async () => {
    await page.click('[data-layer="classes"]');
    await page.focus('[data-item="context-free"]');
    await page.keyboard.press("Enter");
    assert.equal(await page.textContent(".layer-panel h3"), "Context-free languages (Type 2)");
  });
});

// Whether the whole of an element is in the window, and where its top is.
const onScreen = (page, selector) => page.evaluate((one) => {
  const r = document.querySelector(one).getBoundingClientRect();
  return { whole: r.top >= -1 && r.bottom <= window.innerHeight + 1, top: r.top };
}, selector);

test("opening an item scrolls the view's own box, never the host around it", async (t) => {
  const page = await openPage({ width: 1280, height: 700 });
  t.after(() => page.close());
  // A host with a header, and the view in a narrow box below it that does not quite fit.
  await page.evaluate(() => {
    const header = document.createElement("header");
    header.style.height = "80px";
    const view = document.querySelector(".layer-view");
    view.before(header);
    Object.assign(view.style, { width: "500px", height: "700px" });
  });
  // dispatchEvent, so that the test itself scrolls nothing.
  await page.locator('[data-item="regular"]').dispatchEvent("click");
  await page.waitForSelector(".layer-panel h3");
  assert.deepEqual(await page.evaluate(() => [
    document.getElementById("root").scrollTop, document.body.scrollTop, window.scrollY,
  ]), [0, 0, 0], "the host was scrolled");
  const { top } = await onScreen(page, ".layer-panel h3");
  assert.ok(top > 80 && top < 450, `the details were not brought into view: ${top}`);
});

describe("on a phone, with the details below the list", () => {
  let page;
  before(async () => { page = await openPage(VIEWPORTS.phone, "?item=lexical"); });
  after(async () => { await page?.close(); });

  test("the review notice stays on screen", async () => {
    assert.ok((await onScreen(page, ".layer-panel h3")).top < VIEWPORTS.phone.height / 2, "lexical is shown");
    assert.ok((await onScreen(page, ".layer-review")).whole, "after loading with an item");
    await page.click('[data-item="syntax"]');
    assert.ok((await onScreen(page, ".layer-review")).whole, "after opening an item");
  });

  test("the keyboard follows to the details", async () => {
    await page.click('[data-layer="classes"]');
    await page.focus('[data-item="regular"]');
    await page.keyboard.press("Enter");
    const focused = () => page.evaluate(() => ({
      tag: document.activeElement.tagName,
      inDetails: Boolean(document.activeElement.closest(".layer-panel")),
    }));
    assert.deepEqual(await focused(), { tag: "H3", inDetails: true });
    assert.ok((await onScreen(page, ".layer-panel h3")).whole);
    await page.keyboard.press("Tab");
    assert.ok((await focused()).inDetails, "the next Tab left the details");
  });

  test("tapping the selected item again brings its details back", async () => {
    await page.click('[data-layer="classes"]');
    await page.click('[data-item="regular"]');
    const shown = (await onScreen(page, ".layer-panel h3")).top;
    await page.evaluate(() => { document.querySelector(".layer-scroll").scrollTop = 0; });
    await page.locator('[data-item="regular"]').dispatchEvent("click");
    await page.waitForFunction((want) => Math.abs(document.querySelector(".layer-panel h3").getBoundingClientRect().top - want) < 2,
      shown, { timeout: 3000 });
    assert.deepEqual(page.problems, []);
  });
});

test("on a wide screen the focus stays on the chosen item", async (t) => {
  const page = await openPage(VIEWPORTS.desktop);
  t.after(() => page.close());
  await page.focus('[data-item="regular"]');
  await page.keyboard.press("Enter");
  assert.equal(await page.evaluate(() => document.activeElement.dataset.item), "regular");
});

test("the view leaves the diagram's zoom buttons as the app styles them", async (t) => {
  const page = await openPage(VIEWPORTS.desktop, "?item=regular");
  t.after(() => page.close());
  await drawn(page, examples["contains-01"]);
  const [inView, inApp] = await page.evaluate(() => {
    const reference = document.body.appendChild(document.createElement("div"));
    reference.className = "zoom-controls";
    reference.innerHTML = "<button>+</button>";
    return [".layer-view .zoom-controls button", "body > .zoom-controls button"].map((selector) => {
      const style = getComputedStyle(document.querySelector(selector));
      return ["fontSize", "borderRadius", "paddingTop", "paddingLeft", "width", "height", "minHeight", "textAlign"]
        .map((name) => `${name}: ${style[name]}`);
    });
  });
  assert.deepEqual(inView, inApp);
});
