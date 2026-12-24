// The layer view: its content, and what it renders without a browser. Effects and
// clicks are covered by e2e/layers.e2e.js. The stored examples are checked against
// the backend by backend/src/tests/test_layer_examples.py.
import { after, before, test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

const json = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const content = json("./layers.json");
const examples = json("./examples.json");
const LAYERS = ["classes", "grammars", "conversions", "compiler"];

let vite;
let LayerView;
let ItemPanel;

before(async () => {
  vite = await createServer({
    root: fileURLToPath(new URL("../..", import.meta.url)),
    appType: "custom",
    logLevel: "error",
    server: { middlewareMode: true, hmr: false, ws: false, watch: null },
    optimizeDeps: { noDiscovery: true, include: [] },
  });
  ({ default: LayerView, ItemPanel } = await vite.ssrLoadModule("/src/layers/LayerView.jsx"));
});
after(() => vite?.close());

const view = (props) => renderToStaticMarkup(createElement(LayerView, props));
const panel = (props) => renderToStaticMarkup(createElement(ItemPanel, props));
const item = (id) => content.items.find((one) => one.id === id);
const text = (string) => renderToStaticMarkup(createElement("i", null, string)).slice(3, -4);

// What a teacher signs off: every sentence, machine and grammar the view shows.
const fingerprint = ({ layers, items, exampleNotes }, shown) =>
  createHash("sha256").update(JSON.stringify({ layers, items, exampleNotes, shown })).digest("hex");

function reviewProblem(pages, shown) {
  const { date, fingerprint: signed } = pages.review;
  if (date === null) return signed === null ? null : "a fingerprint without a review date";
  const current = fingerprint(pages, shown);
  return signed === current ? null : "marked reviewed, but the recorded fingerprint is not that of this text. " +
    `If the teacher checked exactly this text, record "fingerprint": "${current}" in layers.json; ` +
    "if it changed after the check, it must be checked again.";
}

test("text marked reviewed has not changed since", () => {
  const problem = reviewProblem(content, examples);
  assert.ok(!problem, problem);
});

test("the review check notices a change after sign-off", () => {
  const signed = structuredClone(content);
  signed.review = { date: "2000-01-01", fingerprint: fingerprint(signed, examples) };
  assert.equal(reviewProblem(signed, examples), null);

  const edited = structuredClone(signed);
  edited.items[0].claims[0] += " (changed)";
  assert.ok(reviewProblem(edited, examples));

  const otherMachine = structuredClone(examples);
  otherMachine["contains-01"].dfa.accept_states = ["q0"];
  assert.ok(reviewProblem(signed, otherMachine));

  const unsigned = { ...content, review: { date: "2000-01-01", fingerprint: null } };
  assert.ok(reviewProblem(unsigned, examples));
});

test("a failed review check says which value to record", () => {
  const unsigned = { ...content, review: { date: "2000-01-01", fingerprint: null } };
  assert.ok(reviewProblem(unsigned, examples).includes(`"fingerprint": "${fingerprint(content, examples)}"`));
});

test("the text says which grammars give exactly the regular languages", () => {
  const claims = item("type3-machine").claims.join(" ");
  assert.match(claims, /Right-linear grammars generate exactly the regular languages, and so do left-linear grammars\./);
});

test("the four layers each have items, and every item belongs to one", () => {
  assert.deepEqual(content.layers.map((layer) => layer.id), LAYERS);
  for (const id of LAYERS) assert.ok(content.items.some((one) => one.layer === id), id);
  for (const one of content.items) assert.ok(LAYERS.includes(one.layer), one.id);
  assert.equal(new Set(content.items.map((one) => one.id)).size, content.items.length, "ids repeat");
});

test("every item has a stored example or says it is coming later", () => {
  for (const one of content.items) {
    assert.ok(one.claims.length, one.id);
    assert.ok(one.example === null || (examples[one.example] && content.exampleNotes[one.example]), one.id);
    const html = panel({ item: one });
    assert.equal(html.includes('class="dfa-svg"'), one.example !== null, one.id);
    assert.equal(html.includes("coming later"), one.example === null, one.id);
    for (const claim of one.claims) assert.ok(html.includes(text(claim)), `${one.id}: ${claim}`);
  }
});

test("a topic id is one the syllabus data defines", () => {
  const topics = new URL("../../../backend/src/content/topics.json", import.meta.url);
  for (const { id, topic } of content.items) {
    if (topic === null) continue;
    assert.ok(existsSync(topics) && readFileSync(topics, "utf8").includes(`"${topic}"`), `${id}: ${topic}`);
  }
});

test("the view says it is unreviewed, and states that the nesting is strict", () => {
  const html = view({});
  assert.match(html, /Not yet checked by a teacher/);
  assert.match(html, /strict containment/);
});

test("the language classes are nested, the largest outside", () => {
  const html = view({});
  // The depth of open boxes at each class button.
  let depth = 0;
  const seen = [];
  for (const [, box, close, id] of html.matchAll(/<(?:(div class="layer-box")|(\/div)>|button[^>]*data-item="([^"]+)")/g)) {
    if (box) depth++;
    else if (close && depth) depth--;
    else if (id) seen.push([id, depth]);
  }
  assert.deepEqual(seen, [["recursively-enumerable", 1], ["context-sensitive", 2], ["context-free", 3], ["regular", 4]]);
});

test("the host can choose the item to open first, and an unknown one is ignored", () => {
  const opened = view({ initialItem: "lexical" });
  assert.match(opened, /<h3 tabindex="-1">1\. Lexical analysis<\/h3>/);
  assert.match(opened, /data-item="syntax"/);
  const unknown = view({ initialItem: "nothing-of-the-kind" });
  assert.match(unknown, /data-item="regular"/);
  assert.doesNotMatch(unknown, /<h3/);
});

test("the buttons that need the host are hidden without it", () => {
  const regular = item("regular");
  assert.doesNotMatch(panel({ item: regular }), /Open in generator|Open the lesson/);
  assert.match(panel({ item: regular, onOpenPrompt: () => {} }), /Open in generator/);
  assert.doesNotMatch(panel({ item: regular, onOpenTopic: () => {} }), /Open the lesson/);
  assert.match(panel({ item: { ...regular, topic: "dfa" }, onOpenTopic: () => {} }), /Open the lesson/);
});
