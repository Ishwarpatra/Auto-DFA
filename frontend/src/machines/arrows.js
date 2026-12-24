// Where the arrows of a hand-drawn machine go, and what is written on them.
import { rand } from "../sketch.js";

const ruleText = (kind, e) => {
  if (kind === "pda") return `${e.s}, ${e.pop}→${e.push || "ε"}`;
  if (kind === "tm") return `${e.s}→${e.write}, ${e.move}`;
  return e.s;
};

// One pencil stroke from `from` to `to`, bent towards `ctrl`, with an open head.
function stroke(seed, from, ctrl, to) {
  const n = rand(seed);
  const jitter = (v, k) => (v + (n() - 0.5) * k).toFixed(1);
  const line = (k) => `M ${jitter(from.x, k)} ${jitter(from.y, k)} Q ${jitter(ctrl.x, k * 2.5)} ${jitter(ctrl.y, k * 2.5)} ${jitter(to.x, k)} ${jitter(to.y, k)}`;
  const dir = Math.atan2(to.y - ctrl.y, to.x - ctrl.x);
  const wing = (turn) => `${jitter(to.x - 15 * Math.cos(dir + turn), 2)} ${jitter(to.y - 15 * Math.sin(dir + turn), 2)}`;
  return { d: line(2.4), ghost: line(5), head: `M ${wing(0.5)} L ${to.x} ${to.y} L ${wing(-0.45)}` };
}

// A loop goes on the side of its state that has fewer arrows.
export function loopBelow({ edges, nodes }, p) {
  const above = (id) => nodes.some((n) => n.id === id && n.y < p.y - 80);
  return edges.some((e) => (e.f === p.id && above(e.t)) || (e.t === p.id && above(e.f)));
}

function loop(seed, p, up) {
  const n = rand(seed);
  const jitter = (v) => (v + (n() - 0.5) * 5).toFixed(1);
  const y = p.y - 34 * up;
  const from = { x: p.x - 17, y };
  const to = { x: p.x + 17, y: y - 2 * up };
  const high = p.y - 108 * up;
  const line = () => `M ${jitter(from.x)} ${jitter(from.y)} C ${jitter(p.x - 58)} ${jitter(high)}, ${jitter(p.x + 58)} ${jitter(high)}, ${jitter(to.x)} ${jitter(to.y)}`;
  const dir = Math.atan2(to.y - high, to.x - (p.x + 58));
  const wing = (turn) => `${to.x - 14 * Math.cos(dir + turn)} ${to.y - 14 * Math.sin(dir + turn)}`;
  return { d: line(), ghost: line(), head: `M ${wing(0.5)} L ${to.x} ${to.y} L ${wing(-0.45)}` };
}

export const startArrow = ({ x, y }) => stroke("start", { x: x - 104, y }, { x: x - 72, y }, { x: x - 40, y });

// One entry for each pair of states joined, with its label.
export function arrows(kind, machine) {
  const { nodes, edges } = machine;
  const at = new Map(nodes.map((n) => [n.id, n]));
  const groups = new Map();
  for (const e of edges) {
    const key = `${e.f}>${e.t}`;
    groups.set(key, [...(groups.get(key) ?? []), e]);
  }
  return [...groups].flatMap(([key, rules]) => {
    const { f, t } = rules[0];
    const p = at.get(f);
    const q = at.get(t);
    if (!p || !q) return [];
    const short = kind === "dfa" || kind === "nfa";
    const lines = short ? [rules.map((e) => e.s).sort().join(", ")] : rules.map((e) => ruleText(kind, e));
    let drawn;
    let x;
    let y;
    if (f === t) {
      const up = loopBelow(machine, p) ? -1 : 1;
      drawn = loop(key, p, up);
      x = p.x;
      y = p.y - (102 + (lines.length - 1) * 11) * up;
    } else {
      const dx = q.x - p.x;
      const dy = q.y - p.y;
      const length = Math.hypot(dx, dy) || 1;
      // does the straight line run through another state?
      const blocked = nodes.some((n) => {
        if (n.id === f || n.id === t) return false;
        const u = ((n.x - p.x) * dx + (n.y - p.y) * dy) / (length * length);
        return u > 0.05 && u < 0.95 && Math.hypot(p.x + u * dx - n.x, p.y + u * dy - n.y) < 52;
      });
      let bend = 0;
      if (groups.has(`${t}>${f}`)) bend = blocked ? Math.max(140, length * 0.34) : 64;
      else if (dx < 0 && Math.abs(dy) < -dx && (blocked || Math.abs(dy) < 40)) bend = Math.max(110, length * 0.3);
      else if (blocked) bend = -Math.max(140, length * 0.34);
      const c = { x: (p.x + q.x) / 2 + (dy / length) * bend, y: (p.y + q.y) / 2 - (dx / length) * bend };
      // start and end at the rim of each state
      const trim = (o, k) => {
        const l = Math.hypot(c.x - o.x, c.y - o.y) || 1;
        return { x: o.x + ((c.x - o.x) / l) * k, y: o.y + ((c.y - o.y) / l) * k };
      };
      const a = trim(p, 38);
      const z = trim(q, 42);
      drawn = stroke(key, a, c, z);
      x = (a.x + 2 * c.x + z.x) / 4;
      y = (a.y + 2 * c.y + z.y) / 4;
    }
    return [{ key, f, t, ...drawn, label: { x, y, lines }, name: `Arrow from ${f} to ${t} reading ${lines.join("; ")}` }];
  });
}
