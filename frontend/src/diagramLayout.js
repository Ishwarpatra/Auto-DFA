// Diagram geometry for Canvas.jsx. Plain JS with no DOM, so `node --test` can check it.
//
// States are placed in columns by their distance from the start state (rows when
// `vertical`). Arrows are curves that bend until they miss every unrelated state,
// each label sits on its own arrow, and `bounds` covers everything that is drawn.

export const MAX_FIT_SCALE = 1.3;
const MIN_ZOOM = 0.4;
const MAX_ZOOM = 6;

// Past these the picture cannot be read and takes seconds to lay out.
const MAX_STATES = 30;
const MAX_ARROWS = 70;
const MAX_NAMES = 20;
const MAX_ROWS = 2000;
// A downloaded picture can be far larger than the screen allows, but not endless.
const MAX_PICTURE_STATES = 120;
const MAX_PICTURE_ARROWS = 250;

const MIN_RADIUS = 30;
const MAX_RADIUS = 46;
const MAX_STATE_FONT = 17;
const LINE_HEIGHT = 18;
const LABEL_CHARS_PER_LINE = 14;
const SAMPLE_SPACING = 5;
const MARGIN = 16;
const LABEL_CLEARANCE = 7; // empty space wanted around a label, so it reads as one arrow's
const BENDS = [16, 30, 46, 65, 90, 115, 140, 200, 270, 350, 440, 540];
const MIN_PAIR_BEND = 46; // keeps the arrows there and back clearly apart
const MAX_DETOUR = 1.3; // curve length over the straight distance between the states
const END_GAP = 10; // room between two arrow ends on the same state
const MAX_END_TURN = 1; // radians an end may be moved, so no arrow is dragged to the far side
const LOOP_ANGLES = { horizontal: [-90, 90, -135, -45, 135, 45, 180, 0], vertical: [0, 180, -45, 45, -135, 135, -90, 90] };

export function groupEdges(transitions) {
  const groups = new Map();
  for (const [src, map] of Object.entries(transitions)) {
    for (const [symbol, dest] of Object.entries(map)) {
      const key = `${src}->${dest}`;
      if (!groups.has(key)) groups.set(key, { src, dest, symbols: [] });
      groups.get(key).symbols.push(symbol);
    }
  }
  return [...groups.values()];
}

// Whether the transition table can show every row without slowing the page down.
export const listable = ({ states, alphabet }) => states.length * alphabet.length <= MAX_ROWS;

// Whether a picture of it can be laid out for download.
export const picturable = ({ states, transitions }) =>
  states.length <= MAX_PICTURE_STATES && groupEdges(transitions).length <= MAX_PICTURE_ARROWS;

// The whole machine as a table file: one row for each state, one column for each symbol.
export function tableCsv(dfa) {
  const { start_state, accept_states, alphabet, transitions } = dfa;
  // A spreadsheet runs a cell that starts like a formula, so those are marked as text.
  const cell = (value) => `"${String(value).replace(/^[=+\-@\t\r]/, "'$&").replaceAll('"', '""')}"`;
  const rows = [
    ["state", "start", "accepting", ...alphabet],
    ...readingOrder(dfa).order.map((state) => [
      state,
      state === start_state ? "yes" : "no",
      accept_states.includes(state) ? "yes" : "no",
      ...alphabet.map((symbol) => transitions[state]?.[symbol] ?? ""),
    ]),
  ];
  return rows.map((row) => `${row.map(cell).join(",")}\r\n`).join("");
}

// Why a result must not be drawn, or null if it may be. Anything the server did not
// mark valid is not drawn: students would take a picture to be the right answer.
export function drawingBlocker({ valid, message, dfa }) {
  if (valid !== true) return { reason: "invalid", detail: message || "The server gave no reason." };
  if (dfa.states.length > MAX_STATES || groupEdges(dfa.transitions).length > MAX_ARROWS) {
    return {
      reason: "too-large",
      detail: `This DFA is too large to draw: it has ${dfa.states.length} states. The limit on screen is ${MAX_STATES} states and ${MAX_ARROWS} arrows. A larger one takes more time to prepare, so download it instead.${listable(dfa) ? " The transition table lists it in full." : ""}`,
    };
  }
  return null;
}

export function listNames(names) {
  if (names.length <= MAX_NAMES) return names.join(", ");
  return `${names.slice(0, MAX_NAMES).join(", ")}, … (${names.length} in total)`;
}

// The diagram in words, one sentence per state, for screen readers.
export function describeDfa({ states, start_state, accept_states, transitions }) {
  const count = `${states.length} ${states.length === 1 ? "state" : "states"}`;
  const accepting = accept_states.length ? `Accept states: ${listNames(accept_states)}.` : "No accept states.";
  const edges = groupEdges(transitions);
  return [
    `${count}. Start state ${start_state}. ${accepting}`,
    ...states.map((s) => {
      const moves = edges
        .filter((e) => e.src === s)
        .map((e) => `on ${e.symbols.join(", ")} ${e.dest === s ? "stay in" : "go to"} ${e.dest}`);
      return `From ${s}: ${moves.join("; ") || "no transitions"}.`;
    }),
  ];
}

// The order the machine is read in: the start state, then breadth first. `rank` is
// the number of steps from the start.
function readingOrder({ states, start_state, transitions }) {
  const rank = new Map([[start_state, 0]]);
  const order = [start_state];
  for (let i = 0; i < order.length; i++) {
    for (const next of Object.values(transitions[order[i]] ?? {})) {
      if (!rank.has(next)) {
        rank.set(next, rank.get(order[i]) + 1);
        order.push(next);
      }
    }
  }
  const unreachable = Math.max(...rank.values()) + 1;
  for (const s of states) {
    if (!rank.has(s)) {
      rank.set(s, unreachable);
      order.push(s);
    }
  }
  return { rank, order };
}

// Every transition as one row, in reading order: the same data the drawing uses.
export function transitionRows(dfa) {
  const position = (symbol) => dfa.alphabet.indexOf(symbol);
  return readingOrder(dfa).order.flatMap((from) =>
    Object.entries(dfa.transitions[from] ?? {})
      .sort(([a], [b]) => position(a) - position(b))
      .map(([symbol, to]) => ({ from, symbol, to })));
}

// What to highlight while a state ({ state }) or an arrow ({ src, dest }) is traced.
export function traced(edges, target) {
  if (!target) return null;
  const chosen = edges.filter((e) =>
    target.state === undefined ? e.src === target.src && e.dest === target.dest : e.src === target.state || e.dest === target.state);
  return {
    states: new Set([...(target.state === undefined ? [] : [target.state]), ...chosen.flatMap((e) => [e.src, e.dest])]),
    edges: new Set(chosen.map((e) => `${e.src}->${e.dest}`)),
  };
}

// Ways to space the states, tried in turn until nothing hides anything else. A
// wider drawing is smaller on screen, so the usual spacing is always tried first.
// `stagger` shifts every other column, so a long arrow can pass between states.
const SPACINGS = [
  { along: 1, across: 1, stagger: 0 },
  { along: 1, across: 1.5, stagger: 0 },
  { along: 1.8, across: 1.8, stagger: 0 },
  { along: 1.6, across: 1.8, stagger: 0.5 },
  { along: 1, across: 2.2, stagger: 0.33 },
  { along: 2.6, across: 2.6, stagger: 0.25 },
];

function placeStates(dfa, radius, vertical, spacing) {
  // Reading order also orders the states inside a column.
  const { rank, order } = readingOrder(dfa);
  const columns = new Map();
  for (const s of order) {
    if (!columns.has(rank.get(s))) columns.set(rank.get(s), []);
    columns.get(rank.get(s)).push(s);
  }

  const along = (2 * radius + (vertical ? 100 : 110)) * spacing.along;
  const across = (2 * radius + (vertical ? 70 : 90)) * spacing.across;
  const positions = new Map();
  for (const [r, column] of columns) {
    column.forEach((s, i) => {
      const a = r * along;
      const c = (i - (column.length - 1) / 2 + (r % 2 ? spacing.stagger : 0)) * across;
      positions.set(s, vertical ? { x: c, y: a } : { x: a, y: c });
    });
  }
  return positions;
}

const towards = (from, to, distance) => {
  const d = Math.hypot(to.x - from.x, to.y - from.y) || 1;
  return { x: from.x + ((to.x - from.x) / d) * distance, y: from.y + ((to.y - from.y) / d) * distance };
};
const polar = (centre, degrees, distance) => ({
  x: centre.x + Math.cos((degrees * Math.PI) / 180) * distance,
  y: centre.y + Math.sin((degrees * Math.PI) / 180) * distance,
});

// Point at parameter t of a Bezier curve with any number of control points.
function bezier(control, t) {
  let pts = control;
  while (pts.length > 1) {
    pts = pts.slice(1).map((p, i) => ({ x: pts[i].x + (p.x - pts[i].x) * t, y: pts[i].y + (p.y - pts[i].y) * t }));
  }
  return pts[0];
}

function curve(control) {
  let length = 0;
  for (let i = 1; i < control.length; i++) length += Math.hypot(control[i].x - control[i - 1].x, control[i].y - control[i - 1].y);
  const count = Math.max(16, Math.ceil(length / SAMPLE_SPACING));
  const points = Array.from({ length: count + 1 }, (_, i) => bezier(control, i / count));
  const f = (p) => `${+p.x.toFixed(1)} ${+p.y.toFixed(1)}`;
  const d = `M ${f(control[0])} ${control.length === 3 ? "Q" : "C"} ${control.slice(1).map(f).join(" ")}`;
  return { control, points, d };
}

const lengthOf = (points) => points.slice(1).reduce((sum, p, i) => sum + Math.hypot(p.x - points[i].x, p.y - points[i].y), 0);

// Moves arrow ends around each state until no two sit on top of each other, so every
// arrowhead can be followed back to its own line. Self-loops stay where they are.
function spreadEnds(nodes, arrows, loops, radius) {
  const wanted = 2 * Math.asin(END_GAP / (2 * radius));
  const turn = (a) => Math.atan2(Math.sin(a), Math.cos(a)); // into -PI..PI
  for (const node of nodes) {
    const angle = (p) => Math.atan2(p.y - node.y, p.x - node.x);
    const ends = [
      ...arrows.filter((e) => e.src === node.id).map((e) => ({ edge: e, index: 0, angle: angle(e.control[0]) })),
      ...arrows.filter((e) => e.dest === node.id).map((e) => ({ edge: e, index: 2, angle: angle(e.control[2]) })),
      ...loops.filter((e) => e.src === node.id).flatMap((e) => [e.control[0], e.control[3]].map((p) => ({ fixed: true, angle: angle(p) }))),
    ];
    // With very many arrows the full gap does not fit round the circle.
    const apart = Math.min(wanted, (2 * Math.PI) / (ends.length + 1));
    for (const end of ends) end.from = end.angle;
    for (let pass = 0; pass < 40; pass++) {
      ends.sort((a, b) => a.angle - b.angle);
      let moved = false;
      ends.forEach((a, i) => {
        const b = ends[(i + 1) % ends.length];
        const gap = (b.angle - a.angle + 2 * Math.PI) % (2 * Math.PI);
        if (a === b || gap >= apart || (a.fixed && b.fixed)) return;
        const push = (apart - gap + 0.001) / (a.fixed || b.fixed ? 1 : 2);
        if (!a.fixed) a.angle = turn(a.angle - push);
        if (!b.fixed) b.angle = turn(b.angle + push);
        moved = true;
      });
      if (!moved) break;
    }
    for (const end of ends.filter((e) => !e.fixed)) {
      const reach = radius + (end.index ? 2 : 0);
      end.angle = end.from + Math.max(-MAX_END_TURN, Math.min(MAX_END_TURN, turn(end.angle - end.from)));
      const control = [...end.edge.control];
      control[end.index] = { x: node.x + Math.cos(end.angle) * reach, y: node.y + Math.sin(end.angle) * reach };
      Object.assign(end.edge, curve(control));
    }
  }
}

// Buckets of curve points, so "is anything near here?" stays fast on big machines.
function pointGrid(cell) {
  const cells = new Map();
  const key = (i, j) => i * 100003 + j;
  return {
    clear: () => cells.clear(),
    add(points, owner) {
      for (const p of points) {
        const k = key(Math.floor(p.x / cell), Math.floor(p.y / cell));
        if (!cells.has(k)) cells.set(k, []);
        cells.get(k).push({ ...p, owner });
      }
    },
    near(p, distance) {
      const i = Math.floor(p.x / cell);
      const j = Math.floor(p.y / cell);
      for (let a = i - 1; a <= i + 1; a++) {
        for (let b = j - 1; b <= j + 1; b++) {
          if (cells.get(key(a, b))?.some((q) => Math.hypot(q.x - p.x, q.y - p.y) < distance)) return true;
        }
      }
      return false;
    },
    inside(box, owner) {
      let found = 0;
      for (let i = Math.floor(box.minX / cell); i <= Math.floor(box.maxX / cell); i++) {
        for (let j = Math.floor(box.minY / cell); j <= Math.floor(box.maxY / cell); j++) {
          for (const q of cells.get(key(i, j)) ?? []) {
            if (q.owner !== owner && q.x > box.minX && q.x < box.maxX && q.y > box.minY && q.y < box.maxY) found++;
          }
          if (found >= 10) return found;
        }
      }
      return found;
    },
  };
}

const boxAround = (x, y, w, h) => ({ minX: x - w / 2, minY: y - h / 2, maxX: x + w / 2, maxY: y + h / 2 });
const overlapArea = (a, b) =>
  Math.max(0, Math.min(a.maxX, b.maxX) - Math.max(a.minX, b.minX)) *
  Math.max(0, Math.min(a.maxY, b.maxY) - Math.max(a.minY, b.minY));

function labelLines(symbols) {
  const lines = [""];
  symbols.forEach((symbol, i) => {
    const piece = i < symbols.length - 1 ? `${symbol},` : symbol;
    const line = lines[lines.length - 1];
    if (line && line.length + piece.length + 1 > LABEL_CHARS_PER_LINE) lines.push(piece);
    else lines[lines.length - 1] = line ? `${line} ${piece}` : piece;
  });
  return lines;
}

// How many times something hides something else: a label on a state, on another
// label or on an arrowhead, or an arrow through a state it does not connect.
function countHidden({ nodes, edges }) {
  const boxes = edges.map(({ label }) => boxAround(label.x, label.y, label.w, label.h));
  let count = 0;
  edges.forEach((edge, i) => {
    const tip = edge.points[edge.points.length - 1];
    for (const n of nodes) {
      if (overlapArea(boxes[i], boxAround(n.x, n.y, 2 * n.r, 2 * n.r))) count++;
      if (n.id !== edge.src && n.id !== edge.dest && edge.points.some((p) => Math.hypot(p.x - n.x, p.y - n.y) < n.r)) count++;
    }
    boxes.forEach((box, j) => {
      if (j > i && overlapArea(boxes[i], box)) count++;
      if (j !== i && tip.x > box.minX && tip.x < box.maxX && tip.y > box.minY && tip.y < box.maxY) count++;
    });
  });
  return count;
}

export function layoutDiagram(dfa, { vertical = false } = {}) {
  // A machine too large for the screen is only downloaded, and one try is slow enough.
  const onScreen = dfa.states.length <= MAX_STATES && groupEdges(dfa.transitions).length <= MAX_ARROWS;
  let best = null;
  for (const spacing of onScreen ? SPACINGS : SPACINGS.slice(0, 1)) {
    const layout = arrange(dfa, vertical, spacing);
    const hidden = countHidden(layout);
    if (!best || hidden < best.hidden) best = { layout, hidden };
    if (!hidden) break;
  }
  return best.layout;
}

function arrange(dfa, vertical, spacing) {
  const longest = dfa.states.reduce((n, s) => Math.max(n, s.length), 0);
  const radius = Math.min(MAX_RADIUS, Math.max(MIN_RADIUS, longest * 5 + 10));
  const positions = placeStates(dfa, radius, vertical, spacing);
  const nodes = dfa.states.map((id) => ({
    id,
    ...positions.get(id),
    r: radius,
    fontSize: Math.min(MAX_STATE_FONT, (2 * radius - 8) / (Math.max(id.length, 1) * 0.6)),
  }));
  const start = positions.get(dfa.start_state);
  const grid = pointGrid(14);

  // The start arrow comes first so that nothing else is drawn across it.
  const outward = vertical ? -90 : 180;
  const startArrow = { from: polar(start, outward, radius + 46), to: polar(start, outward, radius + 2) };
  startArrow.text = vertical
    ? { x: startArrow.from.x, y: startArrow.from.y - 12, w: 46, h: 16 }
    : { x: startArrow.from.x - 27, y: startArrow.from.y, w: 46, h: 16 };
  grid.add(curve([startArrow.from, startArrow.to]).points, startArrow);

  const groups = groupEdges(dfa.transitions).filter((e) => positions.has(e.src) && positions.has(e.dest));
  const pairs = new Set(groups.map((e) => `${e.src}->${e.dest}`));
  const span = (e) => Math.hypot(positions.get(e.dest).x - positions.get(e.src).x, positions.get(e.dest).y - positions.get(e.src).y);
  const loops = groups.filter((e) => e.src === e.dest);
  const arrows = groups.filter((e) => e.src !== e.dest).sort((a, b) => span(a) - span(b));

  const extent = (points) => points.reduce((b, p) => ({
    minX: Math.min(b.minX, p.x), minY: Math.min(b.minY, p.y), maxX: Math.max(b.maxX, p.x), maxY: Math.max(b.maxY, p.y),
  }), { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity });
  const touches = (a, b, by) => a.minX - by < b.maxX && a.maxX + by > b.minX && a.minY - by < b.maxY && a.maxY + by > b.minY;

  const nodeHits = (points, edge, clearance) => {
    const around = extent(points);
    return nodes.reduce((hits, n, i) => {
      if (n.id === edge.src || n.id === edge.dest || !touches(nodeBoxes[i], around, clearance)) return hits;
      return hits + points.filter((p) => Math.hypot(p.x - n.x, p.y - n.y) < n.r + clearance).length;
    }, 0);
  };

  const nodeBoxes = nodes.map((n) => boxAround(n.x, n.y, 2 * n.r + 4, 2 * n.r + 4));
  const labels = []; // boxes of the labels placed so far
  const startText = boxAround(startArrow.text.x, startArrow.text.y, startArrow.text.w, startArrow.text.h);
  const slots = Array.from({ length: 41 }, (_, i) => 0.5 + (i % 2 ? 1 : -1) * Math.ceil(i / 2) * 0.02);

  // Slide a label along its arrow, nearest the middle first, to the clearest spot.
  const placeLabel = (edge, control) => {
    const lines = labelLines(edge.symbols);
    const w = Math.max(...lines.map((l) => l.length)) * 9 + 14;
    const h = lines.length * LINE_HEIGHT + 8;
    const cost = (slot) => {
      const at = bezier(control, slot);
      const box = boxAround(at.x, at.y, w, h);
      const zone = boxAround(at.x, at.y, w + 2 * LABEL_CLEARANCE, h + 2 * LABEL_CLEARANCE);
      const wide = boxAround(at.x, at.y, w + 4 * LABEL_CLEARANCE, h + 4 * LABEL_CLEARANCE);
      const covered = [...labels, startText, ...nodeBoxes].reduce((sum, other) => sum + overlapArea(box, other), 0);
      const crowded = labels.some((other) => overlapArea(wide, other) > 0);
      return (covered && 1000 + covered) + (crowded ? 100 : 0) + grid.inside(zone, edge) * 20 + Math.abs(slot - 0.5) * 10;
    };
    let best = 0.5, bestCost = Infinity;
    for (const slot of slots) {
      // Slots run outwards from the middle, so no later one can cost less than this.
      if (Math.abs(slot - 0.5) * 10 >= bestCost) break;
      const c = cost(slot);
      if (c < bestCost) [best, bestCost] = [slot, c];
    }
    const at = bezier(control, best);
    return { label: { x: at.x, y: at.y, w, h, lines }, cost: bestCost };
  };

  // How much a curve runs over, or close by, labels that are already placed.
  const labelHits = (points) => {
    const around = extent(points);
    return labels.reduce((hits, box) => !touches(box, around, LABEL_CLEARANCE) ? hits : hits + points.filter((p) =>
      p.x > box.minX - LABEL_CLEARANCE && p.x < box.maxX + LABEL_CLEARANCE &&
      p.y > box.minY - LABEL_CLEARANCE && p.y < box.maxY + LABEL_CLEARANCE).length, 0);
  };

  // Picks the cheapest curve together with the label that would go on it. `options`
  // are ordered so that floor(option), the least it can cost, never decreases.
  const settle = (edge, options, floor, build, curveCost) => {
    let best, bestCost = Infinity;
    for (const option of options) {
      if (floor(option) >= bestCost) break;
      const candidate = build(option);
      let cost = floor(option) + curveCost(candidate.points) + labelHits(candidate.points) * 20;
      if (cost >= bestCost) continue;
      const placed = placeLabel(edge, candidate.control);
      cost += placed.cost;
      if (cost < bestCost) [best, bestCost] = [{ ...candidate, label: placed.label }, cost];
    }
    Object.assign(edge, { d: best.d, points: best.points, control: best.control, label: best.label });
    grid.add(edge.points, edge);
    labels.push(boxAround(edge.label.x, edge.label.y, edge.label.w, edge.label.h));
  };

  for (const edge of arrows) {
    const a = positions.get(edge.src);
    const b = positions.get(edge.dest);
    const d = span(edge);
    const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
    const normal = { x: -(b.y - a.y) / d, y: (b.x - a.x) / d };
    // Two states that point at each other bend to opposite sides (same sign, opposite direction).
    const paired = pairs.has(`${edge.dest}->${edge.src}`);
    const bends = paired ? BENDS.filter((bend) => bend >= MIN_PAIR_BEND) : [0, ...BENDS.flatMap((bend) => [bend, -bend])];
    const route = (bend) => {
      const c = { x: mid.x + normal.x * bend, y: mid.y + normal.y * bend };
      return curve([towards(a, c, radius), c, towards(b, c, radius + 2)]);
    };
    settle(edge, bends, (bend) => Math.abs(bend) * 0.1, route, (points) => {
      const hits = nodeHits(points, edge, 10) * 1000;
      if (hits) return hits;
      const open = points.filter((p) => Math.hypot(p.x - a.x, p.y - a.y) > radius + 22 && Math.hypot(p.x - b.x, p.y - b.y) > radius + 22);
      const detour = lengthOf(points) / d > MAX_DETOUR ? 600 : 0;
      return detour + open.filter((p) => grid.near(p, 10)).length * 8;
    });
  }

  const angles = LOOP_ANGLES[vertical ? "vertical" : "horizontal"];
  for (const edge of loops) {
    const p = positions.get(edge.src);
    const loop = (angle) =>
      curve([polar(p, angle - 22, radius), polar(p, angle - 34, radius + 68), polar(p, angle + 34, radius + 68), polar(p, angle + 22, radius + 2)]);
    settle(edge, angles, (angle) => angles.indexOf(angle), loop, (points) => {
      const open = points.filter((q) => Math.hypot(q.x - p.x, q.y - p.y) > radius + 8);
      return nodeHits(points, edge, 8) * 1000 + open.filter((q) => grid.near(q, 12)).length * 20;
    });
  }

  spreadEnds(nodes, arrows, loops, radius);
  grid.clear();
  grid.add(curve([startArrow.from, startArrow.to]).points, startArrow);
  for (const edge of [...arrows, ...loops]) grid.add(edge.points, edge);

  // Second pass: the first labels were placed before the later arrows existed.
  const edges = [...arrows, ...loops];
  const boxOfLabel = ({ x, y, w, h }) => boxAround(x, y, w, h);
  labels.length = 0;
  labels.push(...edges.map((e) => boxOfLabel(e.label)));
  edges.forEach((edge, i) => {
    labels.splice(i, 1); // a label must not count itself as an obstacle
    edge.label = placeLabel(edge, edge.control).label;
    labels.splice(i, 0, boxOfLabel(edge.label));
  });
  const boxes = [
    ...nodes.map((n) => boxAround(n.x, n.y, 2 * n.r + 6, 2 * n.r + 6)),
    ...edges.flatMap((e) => e.points.map((p) => boxAround(p.x, p.y, 16, 16))),
    ...edges.map((e) => boxOfLabel(e.label)),
    boxAround(startArrow.from.x, startArrow.from.y, 16, 16),
    boxAround(startArrow.text.x, startArrow.text.y, startArrow.text.w, startArrow.text.h),
  ];
  const bounds = boxes.reduce(
    (all, box) => ({
      minX: Math.min(all.minX, box.minX - MARGIN), minY: Math.min(all.minY, box.minY - MARGIN),
      maxX: Math.max(all.maxX, box.maxX + MARGIN), maxY: Math.max(all.maxY, box.maxY + MARGIN),
    }),
    { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity },
  );
  return { nodes, edges, startArrow, bounds };
}

// The biggest part of the canvas, in pixels, that no overlay (panel, buttons) covers.
function freeRegion(bounds, size, obstacles) {
  const gap = 4;
  let regions = [{ left: 0, top: 0, right: size.width, bottom: size.height }];
  for (const o of obstacles) {
    regions = regions.flatMap((r) => {
      if (o.left >= r.right || o.right <= r.left || o.top >= r.bottom || o.bottom <= r.top) return [r];
      return [
        { ...r, right: o.left - gap }, { ...r, left: o.right + gap },
        { ...r, bottom: o.top - gap }, { ...r, top: o.bottom + gap },
      ].filter((s) => s.right - s.left > 40 && s.bottom - s.top > 40);
    });
  }
  if (!regions.length) regions = [{ left: 0, top: 0, right: size.width, bottom: size.height }];
  const scored = regions.map((r) => ({
    ...r,
    scale: Math.min(MAX_FIT_SCALE, (r.right - r.left) / (bounds.maxX - bounds.minX), (r.bottom - r.top) / (bounds.maxY - bounds.minY)),
    area: (r.right - r.left) * (r.bottom - r.top),
  }));
  return scored.sort((a, b) => b.scale - a.scale || b.area - a.area)[0];
}

// Left to right is the usual way to read a DFA; go top to bottom only when that
// is clearly larger, as on a phone.
export function pickLayout(across, down, size, obstacles) {
  return freeRegion(down.bounds, size, obstacles).scale > freeRegion(across.bounds, size, obstacles).scale * 1.15 ? down : across;
}

// view = { zoom, panX, panY }: zoom 1 and no pan shows the whole diagram. Zoom is
// about the middle of the visible area; pan is in diagram units.
export function viewBoxFor(bounds, size, obstacles, view) {
  const region = freeRegion(bounds, size, obstacles);
  const scale = region.scale * view.zoom;
  const x = (bounds.minX + bounds.maxX) / 2 + view.panX - (region.left + region.right) / 2 / scale;
  const y = (bounds.minY + bounds.maxY) / 2 + view.panY - (region.top + region.bottom) / 2 / scale;
  return { x, y, width: size.width / scale, height: size.height / scale };
}

// Keeps zoom in range and the middle of the view over the diagram, so it cannot be lost.
export function clampView({ zoom, panX, panY }, bounds) {
  const limit = (value, max) => Math.max(-max, Math.min(max, value));
  return {
    zoom: Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoom)),
    panX: limit(panX, (bounds.maxX - bounds.minX) / 2),
    panY: limit(panY, (bounds.maxY - bounds.minY) / 2),
  };
}