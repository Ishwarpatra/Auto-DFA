import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { cleanWord, demoWord, MAX_WORD, pathFor, runnable, sameDfa, samples } from "./run.js";

const fixtures = JSON.parse(readFileSync(new URL("../e2e/fixtures.json", import.meta.url), "utf8"));
const { dfa } = fixtures["contains '01'"];

test("the path starts at the start state and takes one step for each symbol", () => {
  assert.deepEqual(pathFor(dfa, ""), ["q0"]);
  assert.deepEqual(pathFor(dfa, "1001"), ["q0", "q0", "q1", "q1", "q2"]);
});

test("a symbol with no arrow stops the path instead of failing", () => {
  assert.deepEqual(pathFor(dfa, "0x1"), ["q0", "q1"]);
});

test("only a complete machine over single characters can be run", () => {
  assert.ok(runnable(dfa));
  assert.ok(!runnable({ ...dfa, transitions: { ...dfa.transitions, q1: { 0: "q1" } } }));
  assert.ok(!runnable({ ...dfa, alphabet: ["0", "10"] }));
});

test("typed text keeps only the alphabet, and says what it left out", () => {
  assert.deepEqual(cleanWord(["0", "1"], "0 1a1x"), { word: "011", dropped: " ax" });
  assert.deepEqual(cleanWord(["A", "B"], "abBc"), { word: "ABB", dropped: "c" });
  assert.equal(cleanWord(["a", "A"], "aA").word, "aA");
  assert.equal(cleanWord(["0"], "0".repeat(100)).word.length, MAX_WORD);
});

// The examples are checked against the fixture's language, worked out without the machine.
test("the examples really are accepted and rejected", () => {
  const { accepted, rejected } = samples(dfa);
  assert.equal(accepted.length, 4);
  assert.equal(rejected.length, 4);
  for (const word of accepted) assert.ok(word.includes("01"), word);
  for (const word of rejected) assert.ok(!word.includes("01"), word);
  assert.equal(accepted[0], "01");
  assert.equal(rejected[0], "");
});

test("a machine that accepts everything has no rejected example", () => {
  const all = fixtures["all strings over {0,1}"].dfa;
  assert.deepEqual(samples(all).rejected, []);
  assert.equal(samples(all).accepted.length, 4);
});

test("an explanation is matched only to the same machine", () => {
  assert.ok(sameDfa(dfa, structuredClone(dfa)));
  assert.ok(sameDfa(dfa, { ...dfa, states: [...dfa.states].reverse() }));
  const moved = structuredClone(dfa);
  moved.transitions.q0[1] = "q2";
  assert.ok(!sameDfa(dfa, moved));
  assert.ok(!sameDfa(dfa, { ...dfa, accept_states: ["q1"] }));
  assert.ok(!sameDfa(dfa, undefined));
});

test("the string offered first is accepted, a few symbols long, and visits several states", () => {
  for (const { dfa: machine, valid } of Object.values(fixtures)) {
    if (!valid || !machine.accept_states.length || !runnable(machine)) continue;
    const word = demoWord(machine);
    const path = pathFor(machine, word);
    // an empty string is offered only when nothing short is accepted
    if (word) assert.ok(machine.accept_states.includes(path.at(-1)), word);
    assert.ok(word.length <= 6, word);
  }
  assert.equal(new Set(pathFor(dfa, demoWord(dfa))).size, 3);
});
