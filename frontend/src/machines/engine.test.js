// The drawing screen's machines, checked against second implementations written here
// and against plain statements of each example's language.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  addRule, BLANK, convert, decide, dropSymbol, EPS, fromDfa, problemOf, renameSymbol, shrink, symbolTrouble,
  toDfa, toggleSymbols, wordTree,
} from "./engine.js";
import { EXAMPLES, exampleMachine } from "./examples.js";

const words = (abc, longest) => {
  const all = [""];
  for (let i = 0; i < all.length; i++) if (all[i].length < longest) all.push(...abc.map((c) => all[i] + c));
  return all;
};

// Depth-first search over (state, position): a finite automaton, the plain way.
function reference(m, word) {
  const final = new Set(m.nodes.filter((n) => n.accept).map((n) => n.id));
  const seen = new Set();
  const from = (q, i) => {
    if (seen.has(`${q} ${i}`)) return false;
    seen.add(`${q} ${i}`);
    if (i === word.length && final.has(q)) return true;
    return m.edges.some((e) => e.f === q && ((e.s === EPS && from(e.t, i)) || (e.s === word[i] && from(e.t, i + 1))));
  };
  return Boolean(m.start) && from(m.start, 0);
}

let seed = 7;
const random = (n) => (seed = (seed * 48271) % 2147483647) % n;

function randomMachine(kind) {
  const size = 1 + random(5);
  const nodes = Array.from({ length: size }, (_, i) => ({ id: `q${i}`, x: 0, y: 0, accept: random(3) === 0 }));
  const edges = [];
  for (const { id } of nodes) {
    for (const s of ["0", "1", ...(kind === "nfa" ? [EPS] : [])]) {
      const count = kind === "dfa" ? 1 : random(s === EPS ? 2 : 3);
      for (let k = 0; k < count; k++) {
        const t = `q${random(size)}`;
        if (!edges.some((e) => e.f === id && e.t === t && e.s === s)) edges.push({ f: id, t, s });
      }
    }
  }
  return { nodes, edges, start: "q0", abc: ["0", "1"] };
}

const same = (a, kindA, b, kindB, longest = 6) => {
  for (const word of words(a.abc, longest)) {
    assert.equal(decide(kindB, b, word), decide(kindA, a, word), `${kindA} and ${kindB} differ on "${word}"`);
  }
};

test("finite machines accept what the plain search accepts", () => {
  for (let i = 0; i < 150; i++) {
    const m = randomMachine("nfa");
    for (const word of words(m.abc, 5)) {
      assert.equal(decide("nfa", m, word) === "accepted", reference(m, word), `run ${i}, "${word}"`);
    }
  }
});

test("the word tree ends in an accept exactly when the word is accepted", () => {
  for (let i = 0; i < 100; i++) {
    const m = randomMachine("nfa");
    for (const word of words(m.abc, 3)) {
      const tree = wordTree("nfa", m, word);
      if (!tree.cut) assert.equal(tree.nodes.some((n) => n.ok), reference(m, word), `run ${i}, "${word}"`);
    }
  }
});

test("a shrunk DFA accepts the same words with no two states alike", () => {
  for (let i = 0; i < 200; i++) {
    const m = randomMachine("dfa");
    const result = shrink(m);
    const small = result.minimal ? m : result.machine;
    same(m, "dfa", small, "dfa", 7);
    // every state of the small machine is told apart from every other by some word
    const behaviour = small.nodes.map((n) => words(small.abc, small.nodes.length)
      .map((word) => (reference({ ...small, start: n.id }, word) ? "1" : "0")).join(""));
    assert.equal(new Set(behaviour).size, small.nodes.length, `run ${i}`);
    if (!result.minimal) assert.ok(small.nodes.length < m.nodes.length, `run ${i}`);
  }
});

test("the DFA made from an NFA accepts the same words", () => {
  for (let i = 0; i < 150; i++) {
    const m = randomMachine("nfa");
    const made = toDfa(m);
    if (!made) continue;
    assert.equal(problemOf("dfa", made.machine), "", `run ${i}`);
    same(m, "nfa", made.machine, "dfa");
  }
});

test("a finite machine keeps its words as every other kind, and back", () => {
  for (const x of [...EXAMPLES.dfa, ...EXAMPLES.nfa]) {
    const kind = EXAMPLES.dfa.includes(x) ? "dfa" : "nfa";
    const m = exampleMachine(x);
    for (const to of ["dfa", "nfa", "pda", "tm"]) {
      const other = convert(m, kind, to);
      assert.ok(other, `${x.label} as ${to}`);
      same(m, kind, other.machine, to);
      const back = convert(other.machine, to, "dfa");
      assert.ok(back, `${x.label} back from ${to}`);
      same(m, kind, back.machine, "dfa");
    }
  }
});

test("a machine that uses its stack or tape is not turned into a finite one", () => {
  assert.equal(convert(exampleMachine(EXAMPLES.pda[0]), "pda", "dfa"), null);
  assert.equal(convert(exampleMachine(EXAMPLES.tm[0]), "tm", "dfa"), null);
});

const zerosThenOnes = (w) => /^0*1*$/.test(w) && w.length > 0 && w.split("0").length === w.split("1").length;
const brackets = (w) => {
  let open = 0;
  for (const c of w) if ((open += c === "0" ? 1 : -1) < 0) return false;
  return open === 0;
};
const LANGUAGES = {
  dfa: [(w) => w.includes("01"), (w) => w.endsWith("1"), (w) => (w.split("0").length - 1) % 2 === 0, (w) => w.includes("1")],
  nfa: [(w) => w.endsWith("01"), (w) => w.at(-3) === "1", (w) => /^(0*|1*)$/.test(w)],
  pda: [zerosThenOnes, brackets],
  tm: [() => true, zerosThenOnes],
};

test("every example does what its label says", () => {
  for (const [kind, examples] of Object.entries(EXAMPLES)) {
    examples.forEach((x, i) => {
      for (const word of words(["0", "1"], 8)) {
        assert.equal(decide(kind, exampleMachine(x), word), LANGUAGES[kind][i](word) ? "accepted" : "rejected", `${kind} ${x.label}: "${word}"`);
      }
    });
  }
});

test("long words still get an answer", () => {
  const word = "0".repeat(20) + "1".repeat(20);
  assert.equal(decide("pda", exampleMachine(EXAMPLES.pda[0]), word), "accepted");
  assert.equal(decide("tm", exampleMachine(EXAMPLES.tm[1]), word), "accepted");
  assert.equal(decide("tm", exampleMachine(EXAMPLES.tm[1]), `${word}1`), "rejected");
});

test("a Turing machine that runs in circles is said to loop, not to reject", () => {
  const nodes = [{ id: "q0", accept: false }, { id: "q1", accept: false }, { id: "q2", accept: true }];
  const step = (f, t, move) => ({ f, t, s: BLANK, write: BLANK, move });
  const m = { nodes, edges: [step("q0", "q1", "L"), step("q1", "q0", "R")], start: "q0", abc: ["0"] };
  assert.equal(decide("tm", m, ""), "loops");
});

test("a DFA reads each symbol once per state: an older arrow moves", () => {
  const m = exampleMachine(EXAMPLES.dfa[0]);
  const { machine, note } = toggleSymbols(m, "dfa", "q0", "q2", ["0"]);
  assert.deepEqual(machine.edges.filter((e) => e.f === "q0" && e.s === "0").map((e) => e.t), ["q2"]);
  assert.match(note, /q0 can only read 0 once/);
  const off = toggleSymbols(machine, "dfa", "q0", "q2", ["0"]).machine;
  assert.equal(off.edges.filter((e) => e.f === "q0" && e.s === "0").length, 0);
  const nfa = toggleSymbols(m, "nfa", "q0", "q2", ["0"]).machine;
  assert.equal(nfa.edges.filter((e) => e.f === "q0" && e.s === "0").length, 2);
});

test("a second Turing rule for the same state and symbol replaces the first", () => {
  const m = exampleMachine(EXAMPLES.tm[0]);
  const { machine, note } = addRule(m, "tm", { f: "q0", t: "q1", s: "0", write: "0", move: "L" });
  assert.equal(machine.edges.filter((e) => e.f === "q0" && e.s === "0").length, 1);
  assert.match(note, /moved/);
});

test("renaming a symbol renames arrows and word, and the answers stay", () => {
  const m = exampleMachine(EXAMPLES.dfa[0]);
  const { machine, word } = renameSymbol(m, "1001", "0", "a");
  assert.deepEqual(machine.abc, ["a", "1"]);
  assert.equal(word, "1aa1");
  for (const w of words(["0", "1"], 6)) {
    assert.equal(decide("dfa", machine, w.replaceAll("0", "a")), decide("dfa", m, w));
  }
  assert.match(symbolTrouble(m, "1"), /already/);
  assert.match(symbolTrouble(exampleMachine(EXAMPLES.tm[1]), "X"), /tape/);
  assert.match(symbolTrouble(m, "ε"), /one letter/);
  assert.equal(symbolTrouble(m, "a"), "");
});

test("removing a symbol removes its arrows and takes it out of the word", () => {
  const { machine, word } = dropSymbol(exampleMachine(EXAMPLES.dfa[0]), "1001", "0");
  assert.ok(machine.edges.every((e) => e.s === "1"));
  assert.equal(word, "11");
  assert.deepEqual(machine.abc, ["1"]);
});

test("the generator's DFA becomes a drawing with the same words", () => {
  const dfa = {
    states: ["b", "a"], alphabet: ["0", "1"], start_state: "a", accept_states: ["b"],
    transitions: { a: { 0: "b", 1: "a" }, b: { 0: "b", 1: "a" } },
  };
  const drawing = fromDfa(dfa);
  assert.equal(drawing.start, "q0");
  for (const word of words(["0", "1"], 5)) assert.equal(decide("dfa", drawing, word) === "accepted", word.endsWith("0"));
  assert.equal(fromDfa({ ...dfa, states: Array.from({ length: 13 }, (_, i) => `s${i}`) }), null);
});
