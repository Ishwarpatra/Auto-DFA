// Ready-made drawings, a few of each kind. engine.test.js checks every one against
// a plain statement of its language.
import { BLANK, EPS } from "./engine.js";

const state = (id, x, y, accept = false) => ({ id, x, y, accept });
const arrows = (f, t, ...symbols) => symbols.map((s) => ({ f, t, s }));
const pd = (f, t, s, pop, push) => ({ f, t, s, pop, push });
const tm = (f, t, s, write, move) => ({ f, t, s, write, move });

export const EXAMPLES = {
  dfa: [
    {
      label: "contains 01", about: "Once 01 has appeared, it stays accepted.", word: "1001",
      nodes: [state("q0", 170, 170), state("q1", 390, 170), state("q2", 610, 170, true)],
      edges: [...arrows("q0", "q0", "1"), ...arrows("q0", "q1", "0"), ...arrows("q1", "q1", "0"), ...arrows("q1", "q2", "1"), ...arrows("q2", "q2", "0", "1")],
    },
    {
      label: "ends with 1", about: "The state is the last symbol read.", word: "0101",
      nodes: [state("q0", 220, 170), state("q1", 480, 170, true)],
      edges: [...arrows("q0", "q0", "0"), ...arrows("q0", "q1", "1"), ...arrows("q1", "q1", "1"), ...arrows("q1", "q0", "0")],
    },
    {
      label: "even number of 0s", about: "Each 0 switches between even and odd.", word: "0110",
      nodes: [state("q0", 220, 170, true), state("q1", 480, 170)],
      edges: [...arrows("q0", "q1", "0"), ...arrows("q1", "q0", "0"), ...arrows("q0", "q0", "1"), ...arrows("q1", "q1", "1")],
    },
    {
      label: "one that can shrink", about: "Words with a 1, drawn with a spare state.", word: "001",
      nodes: [state("q0", 170, 170), state("q1", 390, 170), state("q2", 610, 170, true)],
      edges: [...arrows("q0", "q1", "0"), ...arrows("q0", "q2", "1"), ...arrows("q1", "q0", "0"), ...arrows("q1", "q2", "1"), ...arrows("q2", "q2", "0", "1")],
    },
  ],
  nfa: [
    {
      label: "ends with 01", about: "It guesses where the final 01 begins.", word: "1101",
      nodes: [state("q0", 170, 180), state("q1", 390, 180), state("q2", 610, 180, true)],
      edges: [...arrows("q0", "q0", "0", "1"), ...arrows("q0", "q1", "0"), ...arrows("q1", "q2", "1")],
    },
    {
      label: "1 is third from the end", about: "It guesses which 1 is third from the end.", word: "10100",
      nodes: [state("q0", 150, 180), state("q1", 320, 180), state("q2", 490, 180), state("q3", 660, 180, true)],
      edges: [...arrows("q0", "q0", "0", "1"), ...arrows("q0", "q1", "1"), ...arrows("q1", "q2", "0", "1"), ...arrows("q2", "q3", "0", "1")],
    },
    {
      label: "all 0s or all 1s", about: "ε arrows move without reading.", word: "111",
      nodes: [state("q0", 170, 220), state("q1", 420, 140, true), state("q2", 420, 320, true)],
      edges: [...arrows("q0", "q1", EPS), ...arrows("q0", "q2", EPS), ...arrows("q1", "q1", "0"), ...arrows("q2", "q2", "1")],
    },
  ],
  pda: [
    {
      label: "some 0s, then as many 1s", about: "Push an A for each 0, pop one for each 1.", word: "0011",
      nodes: [state("q0", 170, 200), state("q1", 420, 200), state("q2", 650, 200, true)],
      edges: [pd("q0", "q0", "0", "Z", "AZ"), pd("q0", "q0", "0", "A", "AA"), pd("q0", "q1", "1", "A", ""), pd("q1", "q1", "1", "A", ""), pd("q1", "q2", EPS, "Z", "Z")],
    },
    {
      label: "0 opens, 1 closes", about: "Brackets: 0 opens one, 1 closes one.", word: "001011",
      nodes: [state("q0", 220, 200), state("q1", 500, 200, true)],
      edges: [pd("q0", "q0", "0", "Z", "AZ"), pd("q0", "q0", "0", "A", "AA"), pd("q0", "q0", "1", "A", ""), pd("q0", "q1", EPS, "Z", "Z")],
    },
  ],
  tm: [
    {
      label: "flip every bit", about: "It rewrites the tape, then accepts.", word: "0110",
      nodes: [state("q0", 220, 200), state("q1", 500, 200, true)],
      edges: [tm("q0", "q0", "0", "1", "R"), tm("q0", "q0", "1", "0", "R"), tm("q0", "q1", BLANK, BLANK, "R")],
    },
    {
      label: "some 0s, then as many 1s", about: "Cross off one 0 and one 1 at a time.", word: "0011",
      nodes: [state("q0", 150, 190), state("q1", 380, 190), state("q2", 610, 190), state("q3", 150, 370), state("q4", 380, 370, true)],
      edges: [
        tm("q0", "q1", "0", "X", "R"), tm("q0", "q3", "Y", "Y", "R"), tm("q1", "q1", "0", "0", "R"), tm("q1", "q1", "Y", "Y", "R"),
        tm("q1", "q2", "1", "Y", "L"), tm("q2", "q2", "0", "0", "L"), tm("q2", "q2", "Y", "Y", "L"), tm("q2", "q0", "X", "X", "R"),
        tm("q3", "q3", "Y", "Y", "R"), tm("q3", "q4", BLANK, BLANK, "R"),
      ],
    },
  ],
};

export const exampleMachine = ({ nodes, edges }) => ({ nodes, edges, start: "q0", abc: ["0", "1"] });
