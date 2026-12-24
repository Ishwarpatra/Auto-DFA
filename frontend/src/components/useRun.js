// Where a run through the machine has got to, and the controls that move it.
import { useEffect, useMemo, useState } from "react";
import { pathFor } from "../run";

const STEP_MS = 900; // between two symbols while playing, at normal speed
const TRAVEL_MS = 600; // for the dot to cross an arrow, at normal speed

export default function useRun(dfa, firstWord = "") {
  // moved: the last change read one more symbol, so the dot should travel.
  const [state, setState] = useState({ word: firstWord, pos: 0, playing: false, moved: false, beat: 0 });
  const [speed, setSpeed] = useState(1);
  const { word, pos, moved, beat } = state;
  const path = useMemo(() => pathFor(dfa, word), [dfa, word]);
  const playing = state.playing && pos < word.length;

  const forward = (now) => ({ ...now, pos: now.pos + 1, moved: true, beat: now.beat + 1 });

  useEffect(() => {
    if (!playing) return undefined;
    const timer = setTimeout(() => setState(forward), pos === 0 ? 200 : STEP_MS / speed);
    return () => clearTimeout(timer);
  }, [playing, pos, speed]);

  const at = path[Math.min(pos, path.length - 1)];
  return {
    word,
    pos,
    path,
    current: at,
    playing,
    done: pos === word.length,
    speed,
    setSpeed,
    // The arrow that brought the machine here.
    taken: pos > 0 && path[pos] !== undefined ? { src: path[pos - 1], dest: path[pos], symbol: word[pos - 1] } : null,
    moved,
    beat,
    travelMs: TRAVEL_MS / speed,
    load: (next) => setState((now) => ({ ...now, word: next, pos: 0, playing: false, moved: false })),
    play: () => setState((now) => ({ ...now, pos: now.pos >= now.word.length ? 0 : now.pos, playing: true, moved: false })),
    pause: () => setState((now) => ({ ...now, playing: false })),
    step: () => setState((now) => (now.pos < now.word.length ? forward({ ...now, playing: false }) : now)),
    back: () => setState((now) => ({ ...now, pos: Math.max(0, now.pos - 1), playing: false, moved: false })),
    reset: () => setState((now) => ({ ...now, pos: 0, playing: false, moved: false })),
    // Read one more symbol now; anything not yet read is dropped.
    feed: (symbol) => setState((now) => forward({ ...now, word: now.word.slice(0, now.pos) + symbol, playing: false })),
  };
}
