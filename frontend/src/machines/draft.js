// What the drawing screen holds. Kept in memory, so that a visit to another screen
// does not throw a drawing away.
import { demoWord } from "../run.js";
import { convert, fromDfa } from "./engine.js";
import { EXAMPLES, exampleMachine } from "./examples.js";

let held = null;

export const exampleDoc = (kind, index = 0) => {
  const x = EXAMPLES[kind][index];
  return { kind, machine: exampleMachine(x), word: x.word };
};

export const readDraft = () => held ?? { doc: exampleDoc("dfa"), saved: {}, note: "" };
export const keepDraft = (draft) => { held = draft; };

// Leaves for the drawing screen with the generator's machine as `kind`. With no
// machine, or one too big to draw by hand, it opens an example of that kind.
export function openInDraw(dfa, kind, word = "") {
  const drawing = dfa && fromDfa(dfa);
  if (drawing) {
    const converted = convert(drawing, "dfa", kind);
    held = { doc: { kind, machine: converted.machine, word: word || demoWord(dfa) }, saved: {}, note: converted.note };
  } else {
    held = { doc: exampleDoc(kind), saved: {}, note: dfa ? "That machine is too big to draw by hand, so this is an example." : "" };
  }
  window.location.assign("#/draw");
}
