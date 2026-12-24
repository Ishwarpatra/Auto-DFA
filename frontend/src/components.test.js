// What the components render, without a browser. Vite, already a dependency,
// compiles the JSX; React's server renderer turns it into text. Effects do not
// run here, so the drawing itself is covered by the browser tests in e2e/.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const fixtures = JSON.parse(readFileSync(new URL("../e2e/fixtures.json", import.meta.url), "utf8"));
const good = fixtures["contains '01'"];

let vite;
const components = {};

before(async () => {
  vite = await createServer({
    root: fileURLToPath(new URL("..", import.meta.url)),
    appType: "custom",
    logLevel: "error",
    // nothing is served: no HMR socket, no file watcher, no dependency scan
    server: { middlewareMode: true, hmr: false, ws: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
  });
  for (const name of ["App", "pages/GeneratorPage", "components/Canvas", "components/TransitionList", "components/ErrorBoundary"]) {
    components[name.split("/").at(-1)] = (await vite.ssrLoadModule(`/src/${name}.jsx`)).default;
  }
});
after(() => vite?.close());

const render = (name, props) => renderToStaticMarkup(createElement(components[name], props));
const canvas = (props) => render("Canvas", { data: null, loading: false, error: null, ...props });
const drawn = (html) => html.includes('class="dfa-svg"');

test("before anything is generated the canvas says so", () => {
  const html = canvas({});
  assert.match(html, /No DFA Generated/);
  assert.ok(!drawn(html));
});

test("while loading, the previous result is not left on screen", () => {
  const html = canvas({ data: good, loading: true });
  assert.match(html, /Architecting DFA/);
  assert.ok(!drawn(html));
  assert.doesNotMatch(html, /Valid/);
});

test("an error replaces the previous result, and its text cannot become markup", () => {
  const html = canvas({ data: good, error: "<img src=x onerror=alert(1)>" });
  assert.match(html, /Error:/);
  assert.match(html, /&lt;img/);
  assert.doesNotMatch(html, /<img/);
  assert.ok(!drawn(html));
});

test("a valid result is drawn, with its properties and every transition in words", () => {
  const html = canvas({ data: good });
  assert.ok(drawn(html));
  assert.match(html, /aria-label="DFA diagram with 3 states, alphabet: 0, 1"/);
  assert.match(html, /✓ Yes/);
  assert.match(html, /From q0: on 0 go to q1; on 1 stay in q0\./);
  assert.match(html, /Transitions \(6\)/);
  for (const label of ["Zoom in", "Zoom out", "Reset zoom"]) assert.match(html, new RegExp(`aria-label="${label}"`));
});

test("two diagrams on one page do not share arrowhead ids", () => {
  const html = renderToStaticMarkup(createElement("div", null,
    createElement(components.Canvas, { data: good, loading: false, error: null }),
    createElement(components.Canvas, { data: good, loading: false, error: null })));
  const ids = [...html.matchAll(/<marker id="([^"]+)"/g)].map((found) => found[1]);
  assert.equal(ids.length, 4);
  assert.equal(new Set(ids).size, 4);
});

for (const [what, valid] of [["false", false], ["absent", undefined], ["the text 'true'", "true"], ["1", 1]]) {
  test(`when "valid" is ${what} no diagram and no transition table are shown`, () => {
    const html = canvas({ data: { dfa: good.dfa, valid, message: "FAIL: '01' -> Got False, Expected True" } });
    assert.match(html, /failed validation, so it is not shown/);
    assert.match(html, /Got False, Expected True/);
    assert.match(html, /✗ No/);
    assert.ok(!drawn(html));
    assert.doesNotMatch(html, /<table/);
  });
}

test("a machine too large to draw is explained, and still listed in the table", () => {
  const html = canvas({ data: fixtures["divisible by 31"] });
  assert.ok(!drawn(html));
  assert.match(html, /too large to draw: it has 31 states/);
  assert.match(html, /<table/);
  assert.match(html, /✓ Yes/);
});

test("a machine with no accept state says none", () => {
  const html = canvas({ data: { valid: true, dfa: { ...good.dfa, accept_states: [] } } });
  assert.match(html, /<em[^>]*>none<\/em>/);
});

test("the transition table starts at the start state and has one row per transition", () => {
  const dfa = fixtures["divisible by 5"].dfa;
  const rows = [...render("TransitionList", { dfa }).matchAll(/<tr[^>]*><td>(.*?)<\/td><td>(.*?)<\/td><td>(.*?)<\/td>/g)];
  assert.equal(rows.length, 10);
  assert.equal(rows[0][1], dfa.start_state);
  for (const [, from, symbol, to] of rows) assert.equal(dfa.transitions[from][symbol], to);
});

test("a table that would freeze the page is not built", () => {
  const states = Array.from({ length: 101 }, (_, i) => `q${i}`);
  const alphabet = Array.from({ length: 20 }, (_, i) => String.fromCharCode(97 + i));
  const html = render("TransitionList", { dfa: { states, alphabet, transitions: {}, start_state: "q0", accept_states: [] } });
  assert.match(html, /Too many transitions to list/);
});

test("the prompt box is labelled, and nothing can be sent while it is empty", () => {
  const html = render("GeneratorPage", {});
  assert.match(html, /<label[^>]*for="dfa-prompt"/);
  assert.match(html, /<textarea id="dfa-prompt"/);
  assert.match(html, /<button class="generate-btn" disabled=""/);
});

test("the app opens on the front page, with a way to the generator", () => {
  const html = render("App", {});
  assert.match(html, /<h1>/);
  assert.match(html, /for="landing-prompt"/);
  assert.match(html, /href="#\/app"/);
});

test("a result that failed validation cannot be run", () => {
  assert.doesNotMatch(canvas({ data: { valid: false, message: "no", dfa: good.dfa } }), /Run a string/);
  assert.match(canvas({ data: good }), /Run a string/);
});

test("a rendering error shows a way to recover instead of a blank page", () => {
  const boundary = new components.ErrorBoundary({ children: "the canvas" });
  assert.equal(boundary.render(), "the canvas");
  boundary.state = components.ErrorBoundary.getDerivedStateFromError(new Error("boom"));
  const html = renderToStaticMarkup(boundary.render());
  assert.match(html, /Something went wrong/);
  assert.match(html, /Retry/);
  assert.doesNotMatch(html, /boom/);
});

const chainOf = (n) => {
  const states = Array.from({ length: n }, (_, i) => `q${i}`);
  return {
    states, alphabet: ["a"], start_state: "q0", accept_states: ["q0"],
    transitions: Object.fromEntries(states.map((s, i) => [s, { a: states[(i + 1) % n] }])),
  };
};

test("a DFA too large to draw can be downloaded as a picture or a table", () => {
  const html = canvas({ data: { valid: true, dfa: chainOf(31) } });
  assert.match(html, /Download the diagram/);
  assert.match(html, /Download the table/);
});

test("past the size a picture can be made for, only the table is offered", () => {
  const html = canvas({ data: { valid: true, dfa: chainOf(121) } });
  assert.doesNotMatch(html, /Download the diagram/);
  assert.match(html, /Download the table/);
});

test("a result that failed validation cannot be downloaded", () => {
  assert.doesNotMatch(canvas({ data: { valid: false, message: "no", dfa: chainOf(31) } }), /Download/);
  assert.doesNotMatch(canvas({ data: good }), /Download/);
});
