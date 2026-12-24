// The machines of the drawing screen: editing, running and converting them, without
// touching the page. A machine is { nodes: [{ id, x, y, accept }], edges, start, abc }.
// An edge is { f, t, s }; a PDA adds { pop, push }, a Turing machine { write, move }.

import { layoutDiagram } from "../diagramLayout.js";

export const EPS = "ε";
export const BLANK = "␣";
export const KINDS = [["dfa", "DFA"], ["nfa", "NFA"], ["pda", "PDA"], ["tm", "Turing"]];
export const NAMES = { dfa: "DFA", nfa: "NFA", pda: "PDA", tm: "Turing machine" };
export const BOTTOM = "Z"; // what a PDA's stack starts with
export const PUSHES = ["", "A", "AA", "AZ", "Z"];
export const MAX_SYMBOLS = 8;
export const MAX_STATES = 30;
export const MAX_DFA_STATES = 16; // largest DFA made from an NFA here

const TREE_NODES = 400; // the most steps a word tree draws
const PDA_CONFIGS = 6000;
const TM_STEPS = 10_000;

// ---------------------------------------------------------------- editing

export function newStateId(nodes) {
  let i = 0;
  while (nodes.some((n) => n.id === `q${i}`)) i++;
  return `q${i}`;
}

export function addState(m, spot) {
  const id = newStateId(m.nodes);
  return { ...m, nodes: [...m.nodes, { id, accept: false, ...spot }], start: m.start || id };
}

export function removeState(m, id) {
  return {
    ...m,
    nodes: m.nodes.filter((n) => n.id !== id),
    edges: m.edges.filter((e) => e.f !== id && e.t !== id),
    start: m.start === id ? null : m.start,
  };
}

export const removeArrow = (m, f, t) => ({ ...m, edges: m.edges.filter((e) => !(e.f === f && e.t === t)) });

// A Turing machine stops in an accept state, so such a state loses its arrows out.
export function setAccept(m, kind, id, accept) {
  const out = kind === "tm" && accept && m.edges.some((e) => e.f === id);
  return {
    machine: {
      ...m,
      nodes: m.nodes.map((n) => (n.id === id ? { ...n, accept } : n)),
      edges: out ? m.edges.filter((e) => e.f !== id) : m.edges,
    },
    note: out ? `${id} accepts, so its arrows out are gone.` : "",
  };
}

// DFA and NFA arrows are switched one symbol at a time (or all at once). A DFA reads
// each symbol once in each state, so an older arrow for it moves.
export function toggleSymbols(m, kind, f, t, symbols) {
  const on = (s) => m.edges.some((e) => e.f === f && e.t === t && e.s === s);
  if (symbols.length === 1 && on(symbols[0])) {
    return { machine: { ...m, edges: m.edges.filter((e) => !(e.f === f && e.t === t && e.s === symbols[0])) }, note: "" };
  }
  const moved = kind === "dfa" ? m.edges.filter((e) => e.f === f && e.t !== t && symbols.includes(e.s)).map((e) => e.s) : [];
  const kept = m.edges.filter((e) => !(e.f === f && symbols.includes(e.s) && (kind === "dfa" || e.t === t)));
  return {
    machine: { ...m, edges: [...kept, ...symbols.map((s) => ({ f, t, s }))] },
    note: moved.length ? `${f} can only read ${moved.join(" and ")} once, so that arrow moved.` : "",
  };
}

// A PDA or Turing arrow, with all its parts. This Turing machine is deterministic.
export function addRule(m, kind, rule) {
  const same = (e) => e.f === rule.f && e.s === rule.s
    && (kind === "tm" || (e.t === rule.t && e.pop === rule.pop && e.push === rule.push));
  const moved = kind === "tm" && m.edges.some((e) => same(e) && e.t !== rule.t);
  return {
    machine: { ...m, edges: [...m.edges.filter((e) => !same(e)), rule] },
    note: moved ? `${rule.f} can only read ${rule.s} once, so that rule moved.` : "",
  };
}

// ------------------------------------------------------------- symbols

// Why `symbol` cannot be a new name, or "" when it can.
export function symbolTrouble(m, symbol) {
  if ([...symbol].length !== 1 || /[\s,]/.test(symbol) || symbol === EPS || symbol === BLANK) return "A symbol is one letter or digit.";
  if (m.abc.includes(symbol)) return `${symbol} is already one of your symbols.`;
  if (m.edges.some((e) => e.s === symbol || e.write === symbol)) return `${symbol} is already used on the tape.`;
  return "";
}

// Renaming a symbol renames it in the arrows and in the word too.
export function renameSymbol(m, word, from, to) {
  const swap = (c) => (c === from ? to : c);
  return {
    machine: {
      ...m,
      abc: m.abc.map(swap),
      edges: m.edges.map((e) => ({ ...e, s: swap(e.s), ...(e.write ? { write: swap(e.write) } : {}) })),
    },
    word: [...word].map(swap).join(""),
  };
}

export const nextSymbol = (abc) => [...(abc.length && abc.every((c) => /[a-z]/.test(c)) ? "abcdefgh" : "0123456789")]
  .find((c) => !abc.includes(c));

export function dropSymbol(m, word, symbol) {
  return {
    machine: { ...m, abc: m.abc.filter((c) => c !== symbol), edges: m.edges.filter((e) => e.s !== symbol && e.write !== symbol) },
    word: [...word].filter((c) => c !== symbol).join(""),
  };
}

// ------------------------------------------------------------- running

// Every step the machine can take from one configuration.
function movesFrom(kind, m, word, at) {
  const out = [];
  for (const e of m.edges) {
    if (e.f !== at.q) continue;
    if (kind === "tm") {
      if (e.s !== (at.tape[at.head] || BLANK)) continue;
      const tape = at.tape.slice();
      let head = at.head + (e.move === "R" ? 1 : -1);
      tape[at.head] = e.write;
      if (head < 0) {
        tape.unshift(BLANK);
        head = 0;
      }
      while (tape.length <= head) tape.push(BLANK);
      out.push([e, { q: e.t, i: at.i, stack: "", tape, head }]);
    } else {
      const free = e.s === EPS;
      if (!free && (at.i >= word.length || e.s !== word[at.i])) continue;
      let { stack } = at;
      if (kind === "pda") {
        if (!stack || stack[0] !== e.pop) continue;
        stack = e.push + stack.slice(1);
      }
      out.push([e, { q: e.t, i: at.i + (free ? 0 : 1), stack, tape: at.tape, head: 0 }]);
    }
  }
  return out;
}

const startOf = (m, word) => ({ q: m.start, i: 0, stack: BOTTOM, tape: [...word], head: 0 });
const signature = (c) => `${c.q}|${c.i}|${c.stack}|${c.head}|${c.tape.join("")}`;
const accepting = (m) => new Set(m.nodes.filter((n) => n.accept).map((n) => n.id));

// All the ways of reading `word`, step by step. A branch ends when it accepts (Turing),
// has no arrow, or comes back to where it has already been.
export function wordTree(kind, m, word) {
  if (!m.start) return { nodes: [], depth: 0, cut: false };
  const final = accepting(m);
  const nodes = [{ id: 0, parent: null, depth: 0, via: null, kids: [], at: startOf(m, word) }];
  let cut = false;
  for (let k = 0; k < nodes.length; k++) {
    const n = nodes[k];
    n.ok = final.has(n.at.q) && (kind === "tm" || n.at.i === word.length);
    if (kind === "tm" && n.ok) continue;
    for (let p = n.parent; p !== null && !n.again; p = nodes[p].parent) n.again = signature(nodes[p].at) === signature(n.at);
    if (n.again) continue;
    for (const [via, at] of movesFrom(kind, m, word, n.at)) {
      if (nodes.length >= TREE_NODES) {
        cut = n.cut = true;
        break;
      }
      n.kids.push(nodes.length);
      nodes.push({ id: nodes.length, parent: n.id, depth: n.depth + 1, via, kids: [], at });
    }
  }
  return { nodes, cut, depth: nodes.at(-1).depth };
}

// The answer for `word`: "accepted", "rejected", "loops" or "unknown". Found apart
// from the tree, which may be cut short.
export function decide(kind, m, word) {
  if (!m.start) return "rejected";
  const final = accepting(m);
  if (kind === "dfa" || kind === "nfa") {
    let now = closure(m, [m.start]);
    for (const c of word) now = closure(m, m.edges.filter((e) => e.s === c && now.includes(e.f)).map((e) => e.t));
    return now.some((q) => final.has(q)) ? "accepted" : "rejected";
  }
  if (kind === "tm") {
    let at = startOf(m, word);
    const been = new Set();
    for (let step = 0; step <= TM_STEPS; step++) {
      if (final.has(at.q)) return "accepted";
      const key = signature(at);
      if (been.has(key)) return "loops";
      been.add(key);
      const [move] = movesFrom(kind, m, word, at);
      if (!move) return "rejected";
      at = move[1];
    }
    return "unknown";
  }
  const queue = [startOf(m, word)];
  const been = new Set([signature(queue[0])]);
  let cut = false;
  for (let k = 0; k < queue.length; k++) {
    const at = queue[k];
    if (at.i === word.length && final.has(at.q)) return "accepted";
    for (const [, next] of movesFrom(kind, m, word, at)) {
      const key = signature(next);
      if (been.has(key)) continue;
      // a stack this deep can no longer be emptied by what is left of a short word
      if (next.stack.length > word.length + 40 || queue.length >= PDA_CONFIGS) cut = true;
      else {
        been.add(key);
        queue.push(next);
      }
    }
  }
  return cut ? "unknown" : "rejected";
}

// ------------------------------------------------- properties, conversions

// The generator's own layout, which keeps arrows apart, moved to where a board starts.
// For machines with one arrow for each state and symbol, as every converted one is.
function spread(m) {
  const transitions = Object.fromEntries(m.nodes.map(({ id }) => [id, {}]));
  for (const e of m.edges) transitions[e.f][e.s] = e.t;
  const { nodes } = layoutDiagram({ states: m.nodes.map((n) => n.id), start_state: m.start, accept_states: [], alphabet: m.abc, transitions });
  const at = new Map(nodes.map((n) => [n.id, n]));
  const left = Math.min(...nodes.map((n) => n.x));
  const top = Math.min(...nodes.map((n) => n.y));
  return { ...m, nodes: m.nodes.map((n) => ({ ...n, x: Math.round(150 + at.get(n.id).x - left), y: Math.round(150 + at.get(n.id).y - top) })) };
}

// Places the states. A few go in a row or two, by how many arrows they are from the start.
export function layout(m) {
  if (m.nodes.length > 4) return spread(m);
  const depth = new Map([[m.start, 0]]);
  const queue = [m.start];
  for (let i = 0; i < queue.length; i++) {
    for (const e of m.edges) {
      if (e.f === queue[i] && !depth.has(e.t)) {
        depth.set(e.t, depth.get(queue[i]) + 1);
        queue.push(e.t);
      }
    }
  }
  const far = Math.max(0, ...depth.values()) + 1;
  const columns = new Map();
  for (const { id } of m.nodes) {
    const d = depth.get(id) ?? far;
    columns.set(d, [...(columns.get(d) ?? []), id]);
  }
  const keys = [...columns.keys()].sort((a, b) => a - b);
  const gap = Math.max(160, Math.min(220, 640 / Math.max(1, keys.length - 1)));
  const at = {};
  keys.forEach((d, column) => columns.get(d).forEach((id, row) => {
    const alone = columns.get(d).length === 1;
    at[id] = { x: 150 + column * gap, y: (alone && column % 2 && keys.length > 3 ? 190 : 150) + row * 140 };
  }));
  return { ...m, nodes: m.nodes.map((n) => ({ ...n, ...at[n.id] })) };
}

// Whether every state has exactly one arrow for every symbol.
export function complete(m) {
  return Boolean(m.start) && m.abc.length > 0 && m.nodes.length > 0
    && m.edges.every((e) => m.abc.includes(e.s))
    && m.nodes.every((n) => m.abc.every((c) => m.edges.filter((e) => e.f === n.id && e.s === c).length === 1));
}

// The smallest DFA for the same words: null when this one is not complete yet.
export function shrink(m) {
  if (!complete(m)) return null;
  const to = (q, c) => m.edges.find((e) => e.f === q && e.s === c).t;
  const reach = [m.start];
  for (let k = 0; k < reach.length; k++) {
    for (const c of m.abc) if (!reach.includes(to(reach[k], c))) reach.push(to(reach[k], c));
  }
  const final = accepting(m);
  // states stay together until some symbol sends them to different groups
  let block = new Map(reach.map((q) => [q, final.has(q) ? 1 : 0]));
  let count = 0;
  for (;;) {
    const ids = new Map();
    const next = new Map(reach.map((q) => {
      const key = [block.get(q), ...m.abc.map((c) => block.get(to(q, c)))].join(",");
      if (!ids.has(key)) ids.set(key, ids.size);
      return [q, ids.get(key)];
    }));
    block = next;
    if (ids.size === count) break;
    count = ids.size;
  }
  const lost = m.nodes.map((n) => n.id).filter((q) => !reach.includes(q));
  const groups = Array.from({ length: count }, (_, b) => reach.filter((q) => block.get(q) === b));
  const twins = groups.find((g) => g.length > 1);
  if (!lost.length && !twins) return { minimal: true };
  const why = twins ? `Can shrink: ${twins[0]} and ${twins[1]} act the same` : `Can shrink: ${lost[0]} is never reached`;
  const order = [...new Set(reach.map((q) => block.get(q)))];
  const name = (q) => `q${order.indexOf(block.get(q))}`;
  return {
    minimal: false,
    why,
    machine: layout({
      abc: m.abc,
      start: "q0",
      nodes: order.map((b, i) => ({ id: `q${i}`, accept: final.has(groups[b][0]) })),
      edges: order.flatMap((b) => m.abc.map((c) => ({ f: name(groups[b][0]), t: name(to(groups[b][0], c)), s: c }))),
    }),
  };
}

// The states reachable without reading anything.
function closure(m, states) {
  const out = new Set(states);
  for (const q of out) for (const e of m.edges) if (e.f === q && e.s === EPS) out.add(e.t);
  return [...out].sort();
}

// Subset construction: each new state stands for a set of old ones. Null when too big.
export function toDfa(m) {
  const sets = [closure(m, [m.start])];
  const index = new Map([[sets[0].join(), 0]]);
  const edges = [];
  for (let i = 0; i < sets.length; i++) {
    for (const c of m.abc) {
      const next = closure(m, m.edges.filter((e) => e.s === c && sets[i].includes(e.f)).map((e) => e.t));
      const key = next.join();
      if (!index.has(key)) {
        if (sets.length >= MAX_DFA_STATES) return null;
        index.set(key, sets.length);
        sets.push(next);
      }
      edges.push({ f: `q${i}`, t: `q${index.get(key)}`, s: c });
    }
  }
  const final = accepting(m);
  return {
    machine: layout({ abc: m.abc, start: "q0", edges, nodes: sets.map((set, i) => ({ id: `q${i}`, accept: set.some((q) => final.has(q)) })) }),
    meaning: sets.map((set, i) => `q${i}={${set.join(",")}}`).join("  "),
  };
}

// The same language written as another kind of machine, or null when it cannot be
// done here: a PDA that uses its stack or a Turing machine that uses its tape may
// accept words no finite machine can.
export function convert(m, from, to) {
  if (from === to) return { machine: m, note: "" };
  if (!m.start || !m.nodes.length) return null;
  const plain = (edges) => edges.map(({ f, t, s }) => ({ f, t, s }));
  let finite = null;
  if (from === "dfa" || from === "nfa") finite = { ...m, edges: plain(m.edges) };
  else if (from === "pda" && m.edges.every((e) => e.pop === BOTTOM && e.push === BOTTOM)) finite = { ...m, edges: plain(m.edges) };
  else if (from === "tm") {
    // only moves right, never changes the tape, and accepts exactly on the blank
    const final = accepting(m);
    const reads = !final.has(m.start) && m.edges.every((e) => e.move === "R" && e.write === e.s && (e.s === BLANK) === final.has(e.t));
    if (reads) {
      const ends = new Set(m.edges.filter((e) => e.s === BLANK).map((e) => e.f));
      finite = {
        ...m,
        nodes: m.nodes.filter((n) => !final.has(n.id)).map((n) => ({ ...n, accept: ends.has(n.id) })),
        edges: plain(m.edges.filter((e) => e.s !== BLANK)),
      };
    }
  }
  if (!finite) return null;
  if (to === "nfa") return { machine: finite, note: "Same machine. An NFA may also have several arrows for one symbol." };
  if (to === "pda") {
    return {
      machine: { ...finite, edges: finite.edges.map((e) => ({ ...e, pop: BOTTOM, push: BOTTOM })) },
      note: "Same words, as a PDA. It never changes its stack.",
    };
  }
  let dfa = finite;
  let meaning = "";
  const several = finite.edges.some((e) => e.s === EPS)
    || finite.nodes.some((n) => finite.abc.some((c) => finite.edges.filter((e) => e.f === n.id && e.s === c).length > 1));
  if (several) {
    const made = toDfa(finite);
    if (!made) return null;
    ({ machine: dfa, meaning } = made);
  }
  if (to === "dfa") return { machine: dfa, note: meaning || "Back to a DFA." };
  const yes = newStateId(dfa.nodes);
  const edges = [
    ...dfa.edges.map((e) => ({ ...e, write: e.s, move: "R" })),
    ...dfa.nodes.filter((n) => n.accept).map((n) => ({ f: n.id, t: yes, s: BLANK, write: BLANK, move: "R" })),
  ];
  return {
    machine: layout({ ...dfa, edges, nodes: [...dfa.nodes.map((n) => ({ ...n, accept: false })), { id: yes, accept: true }] }),
    note: `Same words, as a Turing machine. It accepts in ${yes} at the blank.`,
  };
}

// The generator's DFA in the shape used here, with its own state names and no places.
export function asMachine(dfa) {
  return {
    abc: [...dfa.alphabet],
    start: dfa.start_state,
    nodes: dfa.states.map((id) => ({ id, accept: dfa.accept_states.includes(id) })),
    edges: dfa.states.flatMap((f) => dfa.alphabet.flatMap((s) => {
      const t = dfa.transitions[f]?.[s];
      return t === undefined ? [] : [{ f, t, s }];
    })),
  };
}

// The generator's DFA as a drawing of this screen, or null when it is too big for one.
export function fromDfa(dfa) {
  if (dfa.states.length > 12 || dfa.alphabet.length > MAX_SYMBOLS || !dfa.alphabet.every((c) => [...c].length === 1)) return null;
  // start state first, so that it is q0
  const order = [dfa.start_state, ...dfa.states.filter((q) => q !== dfa.start_state)];
  const name = new Map(order.map((q, i) => [q, `q${i}`]));
  return layout({
    abc: [...dfa.alphabet],
    start: "q0",
    nodes: order.map((q) => ({ id: name.get(q), accept: dfa.accept_states.includes(q) })),
    edges: order.flatMap((q) => dfa.alphabet.flatMap((s) => {
      const to = dfa.transitions[q]?.[s];
      return to === undefined ? [] : [{ f: name.get(q), t: name.get(to), s }];
    })),
  });
}

// What still keeps the machine from running as its kind, or "".
export function problemOf(kind, m) {
  if (!m.abc.length) return "Add a symbol first";
  if (!m.nodes.length) return "Blank page";
  if (!m.start) return "Pick a start state";
  if (kind === "dfa") {
    for (const n of m.nodes) {
      const missing = m.abc.find((c) => !m.edges.some((e) => e.f === n.id && e.s === c));
      if (missing) return `${n.id} still needs an arrow for ${missing}`;
    }
  }
  if (kind === "tm" && !m.nodes.some((n) => n.accept)) return "Pick an accept state";
  return "";
}
