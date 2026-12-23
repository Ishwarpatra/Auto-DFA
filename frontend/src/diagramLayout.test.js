import { test } from "node:test";
import assert from "node:assert/strict";
import { clampView, describeDfa, drawingBlocker, layoutDiagram, listNames, pickLayout, viewBoxFor } from "./diagramLayout.js";

const dfa = (accept, transitions) => {
  const states = Object.keys(transitions);
  return { states, alphabet: Object.keys(transitions[states[0]]), start_state: states[0], accept_states: accept, transitions };
};
const t = (a, b) => ({ 0: a, 1: b });
const divisibleBy = (n) => dfa(["r0"], Object.fromEntries(
  Array.from({ length: n }, (_, i) => [`r${i}`, t(`r${(2 * i) % n}`, `r${(2 * i + 1) % n}`)])));

// The shapes the backend returns for the prompts in the brief.
const FIXTURES = {
  "contains '01'": dfa(["q2"], { q0: t("q1", "q0"), q1: t("q1", "q2"), q2: t("q2", "q2") }),
  "divisible by 5": divisibleBy(5),
  "even number of 1s": dfa(["q0"], { q0: t("q0", "q1"), q1: t("q1", "q0") }),
  "divisible by 12": divisibleBy(12),
  "starts with 'ab'": dfa(["q2"], {
    q0: { a: "q1", b: "q_dead" }, q1: { a: "q_dead", b: "q2" },
    q2: { a: "q2", b: "q2" }, q_dead: { a: "q_dead", b: "q_dead" },
  }),
};

// Canvas size in pixels, and what the properties panel and zoom buttons cover.
const DESKTOP = { width: 1030, height: 714 };
const OVERLAYS = [{ left: 814, top: 16, right: 1014, bottom: 220 }, { left: 22, top: 554, right: 62, bottom: 690 }];
const PHONE = { width: 347, height: 520 };
const PHONE_OVERLAYS = [{ left: 8, top: 468, right: 144, bottom: 512 }];
const NONE = [];
const fit = { zoom: 1, panX: 0, panY: 0 };

const boxOf = ({ x, y, w, h }) => ({ minX: x - w / 2, minY: y - h / 2, maxX: x + w / 2, maxY: y + h / 2 });
const overlaps = (a, b) => a.minX < b.maxX && a.maxX > b.minX && a.minY < b.maxY && a.maxY > b.minY;
const nodeBox = (n) => ({ minX: n.x - n.r, minY: n.y - n.r, maxX: n.x + n.r, maxY: n.y + n.r });
const everyPoint = ({ nodes, edges, startArrow }) => {
  const corners = (b) => [{ x: b.minX, y: b.minY }, { x: b.maxX, y: b.maxY }];
  return [
    ...nodes.flatMap((n) => corners(nodeBox(n))),
    ...edges.flatMap((e) => [...e.points, ...corners(boxOf(e.label))]),
    startArrow.from, ...corners(boxOf(startArrow.text)),
  ];
};
// Where a diagram point lands on screen for a given view box.
const project = (vb, size, p) => ({ x: (p.x - vb.x) * size.width / vb.width, y: (p.y - vb.y) * size.height / vb.height });
const centreOf = (b) => ({ x: (b.minX + b.maxX) / 2, y: (b.minY + b.maxY) / 2 });

for (const [name, machine] of Object.entries(FIXTURES)) {
  test(`E08 the default view shows every state, loop and label: ${name}`, () => {
    const layout = layoutDiagram(machine);
    const vb = viewBoxFor(layout.bounds, DESKTOP, NONE, fit);
    for (const p of everyPoint(layout)) {
      const s = project(vb, DESKTOP, p);
      assert.ok(s.x >= 0 && s.x <= DESKTOP.width && s.y >= 0 && s.y <= DESKTOP.height,
        `point ${p.x.toFixed(0)},${p.y.toFixed(0)} is off screen at ${s.x.toFixed(0)},${s.y.toFixed(0)}`);
    }
  });

  test(`E09 zoom keeps the middle of the diagram where it is: ${name}`, () => {
    const { bounds } = layoutDiagram(machine);
    const at = (zoom) => project(viewBoxFor(bounds, DESKTOP, NONE, { ...fit, zoom }), DESKTOP, centreOf(bounds));
    for (const zoom of [0.5, 2]) {
      assert.ok(Math.abs(at(zoom).x - at(1).x) < 1 && Math.abs(at(zoom).y - at(1).y) < 1,
        `zoom ${zoom} moved the centre from ${at(1).x.toFixed(0)},${at(1).y.toFixed(0)} to ${at(zoom).x.toFixed(0)},${at(zoom).y.toFixed(0)}`);
    }
  });

  test(`E10 each label sits on its own arrow and covers no other label or state: ${name}`, () => {
    const { nodes, edges } = layoutDiagram(machine);
    edges.forEach((e, i) => {
      const gap = Math.min(...e.points.map((p) => Math.hypot(p.x - e.label.x, p.y - e.label.y)));
      assert.ok(gap < 6, `label ${e.src}->${e.dest} is ${gap.toFixed(0)} units from its arrow`);
      for (const other of edges.slice(i + 1)) {
        assert.ok(!overlaps(boxOf(e.label), boxOf(other.label)), `labels ${e.src}->${e.dest} and ${other.src}->${other.dest} overlap`);
      }
      for (const n of nodes) assert.ok(!overlaps(boxOf(e.label), nodeBox(n)), `label ${e.src}->${e.dest} covers ${n.id}`);
    });
  });

  test(`no arrow runs through a state it does not connect: ${name}`, () => {
    const { nodes, edges } = layoutDiagram(machine);
    for (const e of edges) {
      for (const n of nodes) {
        if (n.id === e.src || n.id === e.dest) continue;
        const gap = Math.min(...e.points.map((p) => Math.hypot(p.x - n.x, p.y - n.y)));
        assert.ok(gap > n.r + 4, `${e.src}->${e.dest} passes through ${n.id}`);
      }
    }
  });
}

for (const [name, machine] of Object.entries(FIXTURES)) {
  for (const [screen, size, overlays] of [["desktop", DESKTOP, OVERLAYS], ["phone", PHONE, PHONE_OVERLAYS]]) {
    test(`E08/E11 nothing is under the panel or buttons on ${screen}: ${name}`, () => {
      const layout = pickLayout(layoutDiagram(machine), layoutDiagram(machine, { vertical: true }), size, overlays);
      const vb = viewBoxFor(layout.bounds, size, overlays, fit);
      for (const p of everyPoint(layout)) {
        const s = project(vb, size, p);
        assert.ok(s.x >= 0 && s.x <= size.width && s.y >= 0 && s.y <= size.height, `off screen at ${s.x.toFixed(0)},${s.y.toFixed(0)}`);
        for (const o of overlays) {
          assert.ok(!(s.x > o.left && s.x < o.right && s.y > o.top && s.y < o.bottom), `covered at ${s.x.toFixed(0)},${s.y.toFixed(0)}`);
        }
      }
    });
  }
}

test("E10/E11 symbol labels are at least 11 px on screen at default zoom for small machines", () => {
  for (const name of ["contains '01'", "divisible by 5", "even number of 1s", "starts with 'ab'"]) {
    for (const [size, overlays] of [[DESKTOP, OVERLAYS], [PHONE, PHONE_OVERLAYS]]) {
      const machine = FIXTURES[name];
      const layout = pickLayout(layoutDiagram(machine), layoutDiagram(machine, { vertical: true }), size, overlays);
      const px = 15 * size.width / viewBoxFor(layout.bounds, size, overlays, fit).width;
      assert.ok(px >= 11, `${name} at ${size.width}px: ${px.toFixed(1)}px`);
    }
  }
});

test("E09 panning and zooming cannot push the diagram out of view", () => {
  const { bounds } = layoutDiagram(FIXTURES["divisible by 5"]);
  const view = clampView({ zoom: 100, panX: 1e6, panY: -1e6 }, bounds);
  const vb = viewBoxFor(bounds, DESKTOP, NONE, view);
  const middle = { x: vb.x + vb.width / 2, y: vb.y + vb.height / 2 };
  assert.ok(middle.x >= bounds.minX && middle.x <= bounds.maxX && middle.y >= bounds.minY && middle.y <= bounds.maxY);
  assert.ok(view.zoom <= 6);
  assert.ok(clampView({ zoom: 0.0001, panX: 0, panY: 0 }, bounds).zoom >= 0.4);
});

test("long state names fit inside their circles", () => {
  const long = dfa(["(q0,q1,q2)"], { "(q0,q1,q2)": t("(q0,q1,q2)", "(q0,q1,q2)") });
  const [node] = layoutDiagram(long).nodes;
  assert.ok(node.id.length * node.fontSize * 0.6 <= 2 * node.r);
});

const GOOD = FIXTURES["divisible by 5"];

test("E03 a DFA that failed validation is not drawn, and the reason is given", () => {
  const blocker = drawingBlocker({ valid: false, message: "FAIL: '1' -> Got True, Expected False", dfa: GOOD });
  assert.equal(blocker.reason, "invalid");
  assert.match(blocker.detail, /Expected False/);
});

test("E03 a response that does not say it is valid is treated as not valid", () => {
  assert.equal(drawingBlocker({ dfa: GOOD }).reason, "invalid");
  assert.equal(drawingBlocker({ valid: true, dfa: GOOD }), null);
});

test("E04 machines too large to draw are refused", () => {
  assert.equal(drawingBlocker({ valid: true, dfa: divisibleBy(50) }), null);
  assert.equal(drawingBlocker({ valid: true, dfa: divisibleBy(51) }).reason, "too-large");
  // Few states but too many arrows also counts.
  const ids = Array.from({ length: 13 }, (_, i) => `q${i}`);
  const complete = dfa(["q0"], Object.fromEntries(ids.map((s) => [s, Object.fromEntries(ids.map((d, i) => [String(i), d]))])));
  assert.equal(drawingBlocker({ valid: true, dfa: complete }).reason, "too-large");
});

test("E04 long state lists in the panel are cut short", () => {
  assert.equal(listNames(["a", "b"]), "a, b");
  assert.equal(listNames([]), "");
  const many = listNames(Array.from({ length: 5000 }, (_, i) => `q${i}`));
  assert.ok(many.length < 150);
  assert.match(many, /5000 in total/);
});

test("E07 the spoken description gives every transition", () => {
  const lines = describeDfa(FIXTURES["contains '01'"]);
  assert.match(lines[0], /3 states\. Start state q0\. Accept states: q2\./);
  assert.deepEqual(lines.slice(1), [
    "From q0: on 0 go to q1; on 1 stay in q0.",
    "From q1: on 0 stay in q1; on 1 go to q2.",
    "From q2: on 0, 1 stay in q2.",
  ]);
  const none = describeDfa(dfa([], { q0: t("q0", "q0") }));
  assert.match(none[0], /1 state\. Start state q0\. No accept states\./);
});

// Where arrows cross, a label must still clearly belong to one of them.
for (const [name, machine] of Object.entries(FIXTURES)) {
  for (const vertical of [false, true]) {
    test(`E10 other arrows and labels keep clear of each label: ${name}${vertical ? " (top to bottom)" : ""}`, () => {
      const { edges } = layoutDiagram(machine, { vertical });
      const grow = (b, by) => ({ minX: b.minX - by, minY: b.minY - by, maxX: b.maxX + by, maxY: b.maxY + by });
      for (const e of edges) {
        const zone = grow(boxOf(e.label), 6);
        for (const other of edges) {
          if (other === e) continue;
          const through = other.points.some((p) => p.x > zone.minX && p.x < zone.maxX && p.y > zone.minY && p.y < zone.maxY);
          assert.ok(!through, `${other.src}->${other.dest} runs by the label of ${e.src}->${e.dest}`);
          assert.ok(!overlaps(zone, grow(boxOf(other.label), 6)), `labels of ${e.src}->${e.dest} and ${other.src}->${other.dest} are side by side`);
        }
      }
    });
  }
}
