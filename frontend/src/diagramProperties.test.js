// Properties every diagram must have, on random machines (seeded) and on every
// machine in e2e/fixtures.json, which is real backend output.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
  clampView, describeDfa, drawingBlocker, groupEdges, layoutDiagram, pickLayout, transitionRows, viewBoxFor,
} from "./diagramLayout.js";

const fixtures = JSON.parse(readFileSync(new URL("../e2e/fixtures.json", import.meta.url), "utf8"));

// A small seeded generator, so a failure repeats.
function randomSource(seed) {
  let state = seed;
  return (below) => {
    state = (state * 48271) % 2147483647;
    return state % below;
  };
}

// Complete DFAs up to the size where the diagram is meant to stay clean: 8 states
// and 3 symbols (see E13 for larger ones).
function randomMachines(count) {
  const rand = randomSource(20261223);
  return Array.from({ length: count }, (_, i) => {
    const states = Array.from({ length: 1 + rand(8) }, (_, n) => `q${n}`);
    const alphabet = ["a", "b", "c"].slice(0, 1 + rand(3));
    const transitions = Object.fromEntries(states.map((s) => [
      s, Object.fromEntries(alphabet.map((a) => [a, states[rand(states.length)]])),
    ]));
    return [`random machine ${i}`, {
      states, alphabet, transitions, start_state: "q0", accept_states: states.filter(() => rand(3) === 0),
    }];
  });
}

const drawable = Object.entries(fixtures)
  .filter(([, answer]) => !drawingBlocker(answer))
  .map(([prompt, answer]) => [prompt, answer.dfa]);

const boxOf = ({ x, y, w, h }) => ({ minX: x - w / 2, minY: y - h / 2, maxX: x + w / 2, maxY: y + h / 2 });
const circleBox = (n) => ({ minX: n.x - n.r, minY: n.y - n.r, maxX: n.x + n.r, maxY: n.y + n.r });
const overlaps = (a, b) => a.minX < b.maxX && a.maxX > b.minX && a.minY < b.maxY && a.maxY > b.minY;
const cornersOf = (b) => [{ x: b.minX, y: b.minY }, { x: b.maxX, y: b.maxY }];
const everyPoint = ({ nodes, edges, startArrow }) => [
  ...nodes.flatMap((n) => cornersOf(circleBox(n))),
  ...edges.flatMap((e) => [...e.points, ...cornersOf(boxOf(e.label))]),
  startArrow.from, ...cornersOf(boxOf(startArrow.text)),
];
const depthInto = (node, edge) => node.r - Math.min(...edge.points.map((p) => Math.hypot(p.x - node.x, p.y - node.y)));

// Canvas sizes in pixels with what the properties panel and zoom buttons cover.
const overlays = (width, height) => [
  { left: width - 216, top: 16, right: width - 16, bottom: 300 },
  { left: 22, top: height - 160, right: 62, bottom: height - 24 },
];
const CANVASES = [
  ["desktop", { width: 1350, height: 990 }, overlays(1350, 990)],
  ["laptop", { width: 1030, height: 714 }, overlays(1030, 714)],
  ["small window", { width: 470, height: 550 }, overlays(470, 550)],
  ["phone", { width: 347, height: 430 }, [{ left: 8, top: 378, right: 144, bottom: 422 }]],
];
const HOME = { zoom: 1, panX: 0, panY: 0 };

function assertNothingOffScreen(name, machine) {
  const layouts = [layoutDiagram(machine), layoutDiagram(machine, { vertical: true })];
  for (const [screen, size, covered] of CANVASES) {
    const layout = pickLayout(...layouts, size, covered);
    const view = viewBoxFor(layout.bounds, size, covered, HOME);
    for (const p of everyPoint(layout)) {
      const x = ((p.x - view.x) * size.width) / view.width;
      const y = ((p.y - view.y) * size.height) / view.height;
      assert.ok(x >= 0 && x <= size.width && y >= 0 && y <= size.height,
        `${name} on ${screen}: off screen at ${x.toFixed(0)},${y.toFixed(0)}`);
      assert.ok(!covered.some((o) => x > o.left && x < o.right && y > o.top && y < o.bottom),
        `${name} on ${screen}: covered at ${x.toFixed(0)},${y.toFixed(0)}`);
    }
  }
}

function assertReadable(name, machine) {
  for (const vertical of [false, true]) {
    const { nodes, edges } = layoutDiagram(machine, { vertical });
    const where = `${name}${vertical ? " (top to bottom)" : ""}`;
    assert.equal(nodes.length, machine.states.length, `${where}: a state is missing`);
    edges.forEach((e, i) => {
      const gap = Math.min(...e.points.map((p) => Math.hypot(p.x - e.label.x, p.y - e.label.y)));
      assert.ok(gap < 6, `${where}: label ${e.src}->${e.dest} is off its arrow`);
      for (const other of edges.slice(i + 1)) {
        assert.ok(!overlaps(boxOf(e.label), boxOf(other.label)),
          `${where}: labels ${e.src}->${e.dest} and ${other.src}->${other.dest} overlap`);
      }
      for (const other of edges) {
        const tip = other.points.at(-1);
        const at = { minX: tip.x, minY: tip.y, maxX: tip.x, maxY: tip.y };
        assert.ok(other === e || !overlaps(boxOf(e.label), at),
          `${where}: label ${e.src}->${e.dest} hides the head of ${other.src}->${other.dest}`);
      }
      for (const n of nodes) {
        assert.ok(!overlaps(boxOf(e.label), circleBox(n)), `${where}: label ${e.src}->${e.dest} covers ${n.id}`);
        if (n.id !== e.src && n.id !== e.dest) {
          assert.ok(depthInto(n, e) <= 0, `${where}: arrow ${e.src}->${e.dest} runs through ${n.id}`);
        }
      }
    });
  }
}

const RANDOM = randomMachines(200);

test("the default view shows the whole of 200 random diagrams on every screen size", () => {
  for (const [name, machine] of RANDOM) assertNothingOffScreen(name, machine);
});

test("the default view shows the whole of every backend diagram on every screen size", () => {
  assert.ok(drawable.length > 15, "the fixtures were not loaded");
  for (const [name, machine] of drawable) assertNothingOffScreen(name, machine);
});

test("random diagrams: labels on their own arrows and clear, no arrow through another state", () => {
  for (const [name, machine] of RANDOM) assertReadable(name, machine);
});

test("backend diagrams: labels on their own arrows and clear, no arrow through another state", () => {
  for (const [name, machine] of drawable) assertReadable(name, machine);
});

// The DFA for "ends with <word>": each state is how much of the word has just been read.
function endsWith(word) {
  const alphabet = [...new Set(word)].sort();
  const longest = (text) => {
    let n = Math.min(text.length, word.length);
    while (!text.endsWith(word.slice(0, n))) n--;
    return n;
  };
  const states = Array.from({ length: word.length + 1 }, (_, n) => `q${n}`);
  const transitions = Object.fromEntries(states.map((state, n) => [
    state, Object.fromEntries(alphabet.map((a) => [a, `q${longest(word.slice(0, n) + a)}`])),
  ]));
  return { states, alphabet, transitions, start_state: "q0", accept_states: [states.at(-1)] };
}

test("diagrams whose labels list many symbols can be read", () => {
  for (const word of ["compiler", "keyboard", "automata"]) assertReadable(`ends with ${word}`, endsWith(word));
});

test("the table and the spoken description give every transition of 200 random machines", () => {
  for (const [name, machine] of RANDOM) {
    const real = machine.states.flatMap((from) =>
      Object.entries(machine.transitions[from]).map(([symbol, to]) => `${from} ${symbol} ${to}`));
    const rows = transitionRows(machine).map((r) => `${r.from} ${r.symbol} ${r.to}`);
    assert.deepEqual([...rows].sort(), [...real].sort(), name);
    const drawn = layoutDiagram(machine).edges.flatMap((e) => e.symbols.map((s) => `${e.src} ${s} ${e.dest}`));
    assert.deepEqual([...drawn].sort(), [...real].sort(), name);
    const spoken = describeDfa(machine).slice(1);
    assert.equal(spoken.length, machine.states.length, name);
    for (const { src, dest, symbols } of groupEdges(machine.transitions)) {
      const line = spoken[machine.states.indexOf(src)];
      assert.ok(line.includes(`on ${symbols.join(", ")} ${src === dest ? "stay in" : "go to"} ${dest}`), `${name}: ${line}`);
    }
  }
});

test("no amount of zooming or panning moves the middle of the view off the diagram", () => {
  const rand = randomSource(7);
  for (const [name, machine] of RANDOM.slice(0, 60)) {
    const { bounds } = layoutDiagram(machine);
    const [, size, covered] = CANVASES[rand(CANVASES.length)];
    let view = HOME;
    for (let step = 0; step < 30; step++) {
      view = clampView({
        zoom: view.zoom * [0.5, 1 / 1.2, 1.2, 2][rand(4)],
        panX: view.panX + rand(20001) - 10000,
        panY: view.panY + rand(20001) - 10000,
      }, bounds);
      assert.ok(view.zoom >= 0.4 && view.zoom <= 6, name);
      const box = viewBoxFor(bounds, size, covered, view);
      // the diagram and the view must still share some area
      assert.ok(overlaps(bounds, { minX: box.x, minY: box.y, maxX: box.x + box.width, maxY: box.y + box.height }), name);
    }
  }
});
