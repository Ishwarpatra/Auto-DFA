// Running a string through a DFA, without touching the page.

export const MAX_WORD = 40; // symbols that fit on the tape
const MAX_SAMPLE = 16; // longest example string looked for

// Whether every state has an arrow for every symbol and each symbol is one character.
export const runnable = ({ states, alphabet, transitions }) =>
  alphabet.every((symbol) => symbol.length === 1)
  && states.every((state) => alphabet.every((symbol) => transitions[state]?.[symbol] !== undefined));

// The states passed through while reading `word`, start state first.
export function pathFor({ start_state, transitions }, word) {
  const path = [start_state];
  for (const symbol of word) {
    const next = transitions[path.at(-1)]?.[symbol];
    if (next === undefined) break;
    path.push(next);
  }
  return path;
}

// Keeps the characters that are in the alphabet and reports the rest. A letter typed
// in the other case counts when only that case is in the alphabet (hexadecimal).
export function cleanWord(alphabet, text) {
  let word = "";
  let dropped = "";
  for (const char of text) {
    const symbol = [char, char.toLowerCase(), char.toUpperCase()].find((c) => alphabet.includes(c));
    if (symbol) word += symbol;
    else if (!dropped.includes(char)) dropped += char;
  }
  return { word: word.slice(0, MAX_WORD), dropped };
}

// The shortest strings the machine accepts and rejects, up to `count` of each.
export function samples({ alphabet, start_state, accept_states, transitions }, count = 4) {
  const accept = new Set(accept_states);
  const found = { accepted: [], rejected: [] };
  const visits = new Map([[start_state, 1]]);
  const queue = [[start_state, ""]];
  for (let i = 0; i < queue.length; i++) {
    const [state, word] = queue[i];
    const list = accept.has(state) ? found.accepted : found.rejected;
    if (list.length < count) list.push(word);
    if (found.accepted.length === count && found.rejected.length === count) break;
    if (word.length >= MAX_SAMPLE) continue;
    for (const symbol of alphabet) {
      const next = transitions[state]?.[symbol];
      const seen = visits.get(next) ?? 0;
      if (next !== undefined && seen < count) {
        visits.set(next, seen + 1);
        queue.push([next, word + symbol]);
      }
    }
  }
  return found;
}

// A string worth watching: an accepted one a few symbols long that passes through
// as many states as it can.
export function demoWord(dfa) {
  const spread = (word) => new Set(pathFor(dfa, word)).size;
  // byLength[n]: for each state that strings of n symbols reach, the most varied one found.
  const byLength = [new Map([[dfa.start_state, ""]])];
  for (let n = 1; n <= 6; n++) {
    const next = new Map();
    for (const [state, word] of byLength[n - 1]) {
      for (const symbol of dfa.alphabet) {
        const to = dfa.transitions[state]?.[symbol];
        if (to !== undefined && (!next.has(to) || spread(word + symbol) > spread(next.get(to)))) next.set(to, word + symbol);
      }
    }
    byLength.push(next);
  }
  for (const n of [4, 3, 5, 6, 2, 1, 0]) {
    const words = [...byLength[n]].filter(([state]) => dfa.accept_states.includes(state)).map(([, word]) => word);
    if (words.length) return words.reduce((best, word) => (spread(word) > spread(best) ? word : best));
  }
  return "";
}

// Whether two answers from the server describe the same machine. An explanation is
// shown only beside the exact machine it explains.
export function sameDfa(a, b) {
  if (!a || !b) return false;
  const set = (list) => JSON.stringify([...list].sort());
  return a.start_state === b.start_state
    && set(a.states) === set(b.states)
    && set(a.alphabet) === set(b.alphabet)
    && set(a.accept_states) === set(b.accept_states)
    && a.states.every((s) => a.alphabet.every((x) => a.transitions[s]?.[x] === b.transitions[s]?.[x]));
}
