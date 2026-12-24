// The dock under the diagram: run a string one symbol at a time, and read what each
// state remembers.
import { useMemo, useState } from "react";
import { cleanWord, MAX_WORD, samples } from "../run";

const MAX_KEYS = 16; // symbol buttons shown; a larger alphabet is typed instead
const show = (word) => (word === "" ? "empty string" : word);

function Tape({ run }) {
  return (
    <ol className="tape" aria-label={`Tape: ${show(run.word)}, ${run.pos} of ${run.word.length} read`}>
      {[...run.word].map((symbol, i) => (
        <li key={i} className={i < run.pos - 1 ? "is-read" : i === run.pos - 1 ? "is-now" : undefined}>{symbol}</li>
      ))}
      {!run.word && <li className="tape-empty">empty string</li>}
    </ol>
  );
}

function Verdict({ dfa, run, guess }) {
  if (!run.done) return <p className="verdict" role="status">Reading, {run.word.length - run.pos} to go</p>;
  const accepted = dfa.accept_states.includes(run.current);
  return (
    <p className={accepted ? "verdict is-accepted" : "verdict is-rejected"} role="status">
      <strong>{accepted ? "✓ Accepted" : "✕ Rejected"}</strong>{" "}
      {run.current} is {accepted ? "an accept state" : "not an accept state"}.
      {guess !== null && (guess === accepted ? " You guessed right." : " Your guess was wrong. Step back and see where it turned.")}
    </p>
  );
}

// What the last step did, in words.
function Now({ run, explanation }) {
  const state = explanation?.states.find(({ id }) => id === run.current);
  const meaning = state?.meaning;
  const { taken } = run;
  const reason = taken && explanation?.arrows.find((a) => a.from === taken.src && a.symbol === taken.symbol)?.reason;
  return (
    <div className="now" aria-live="polite">
      <p>
        {taken
          ? <>Read <b>{taken.symbol}</b> in {taken.src}, moved to <b>{taken.dest}</b>.</>
          : <>Start in <b>{run.current}</b>. Nothing has been read.</>}
      </p>
      {reason && <p className="now-why">{reason}</p>}
      {meaning && !reason?.startsWith("Now:") && (
        // "Reached by, for example, ..." is not something a state remembers
        <p className="now-why"><b>{run.current}</b>{state.kind === "examples" ? ":" : " remembers:"} {meaning}</p>
      )}
    </div>
  );
}

function States({ run, explanation, unavailable }) {
  if (!explanation) {
    return <p className="dock-note">{unavailable ? `No explanation to show. ${unavailable}` : "Writing the explanation."}</p>;
  }
  return (
    <div className="states-memory">
      <p>{explanation.remember}</p>
      <dl>
        {explanation.states.map(({ id, meaning, accepting }) => (
          <div key={id} className={id === run.current ? "is-now" : undefined}>
            <dt>{id}{accepting ? " ✓" : ""}</dt>
            <dd>{meaning}</dd>
          </div>
        ))}
      </dl>
      {explanation.mistake && <p className="dock-note">{explanation.mistake.text}</p>}
    </div>
  );
}

export default function Simulator({ dfa, run, explanation: answer, onRetryExplanation }) {
  const unavailable = answer?.unavailable;
  const explanation = unavailable ? undefined : answer;
  const [tab, setTab] = useState("run");
  const [guessing, setGuessing] = useState(false);
  const [guessed, setGuessed] = useState({ word: null, accept: null });
  const [dropped, setDropped] = useState("");
  const [full, setFull] = useState(false);
  // Strings whose verdict has been on screen: guessing them again would be no guess.
  const [seen, setSeen] = useState(() => new Set());
  const examples = useMemo(() => samples(dfa), [dfa]);
  const guess = guessing && guessed.word === run.word ? guessed.accept : null;

  if (run.done && !seen.has(run.word)) setSeen(new Set(seen).add(run.word));

  const type = (text) => {
    const cleaned = cleanWord(dfa.alphabet, text);
    setDropped(cleaned.dropped);
    setFull([...text].filter((c) => !cleaned.dropped.includes(c)).length > MAX_WORD);
    run.load(cleaned.word);
  };
  const feed = (symbol) => {
    const tooLong = run.pos >= MAX_WORD;
    setFull(tooLong);
    if (!tooLong) run.feed(symbol);
  };
  const tabButton = (id, label) => (
    <button type="button" aria-pressed={tab === id} onClick={() => setTab(id)}>{label}</button>
  );
  const chips = (words) => words.map((word) => (
    <button key={word} type="button" className="chip" aria-pressed={word === run.word} onClick={() => type(word)}>{show(word)}</button>
  ));
  // Guessing would be no game with the answers labelled, so the two lists are mixed.
  // The empty string is left out: its verdict is on screen before there is anything to guess.
  const mixed = [...examples.accepted, ...examples.rejected].filter(Boolean)
    .sort((a, b) => a.length - b.length || a.localeCompare(b));

  return (
    <section className="dock" aria-label="Run a string">
      {explanation?.language && (
        <p className="reading">
          <span>Read as</span> {explanation.language} <em>Check that this is what you meant.</em>
        </p>
      )}
      {unavailable && (
        <p className="reading is-missing" role="status">
          <span>Not read back</span> {unavailable} <em>Check the machine against your sentence yourself.</em>{" "}
          <button
            type="button"
            onClick={(e) => {
              e.currentTarget.closest(".dock").querySelector(".dock-tabs button").focus();
              onRetryExplanation();
            }}
          >Try again</button>
        </p>
      )}
      <div className="dock-tabs">
        {tabButton("run", "Run a string")}
        {tabButton("states", "What states remember")}
      </div>

      {tab === "states" ? <States run={run} explanation={explanation} unavailable={unavailable} /> : (
        <div className="dock-run">
          <div className="dock-row">
            <label className="word-field">
              <span>String</span>
              <input value={run.word} onChange={(e) => type(e.target.value)} placeholder="empty string" spellCheck="false" autoComplete="off" />
            </label>
            {dfa.alphabet.length <= MAX_KEYS && (
              <div className="keys" role="group" aria-label="Read one symbol">
                {dfa.alphabet.map((symbol) => (
                  <button key={symbol} type="button" onClick={() => feed(symbol)} aria-label={`Read ${symbol}`}>{symbol}</button>
                ))}
              </div>
            )}
          </div>
          {dropped && <p className="dock-note">Left out, not in the alphabet: {dropped.trim() || "space"}</p>}
          {full && <p className="dock-note" role="status">A string here can be at most {MAX_WORD} symbols.</p>}

          <Tape run={run} />

          <div className="dock-row controls">
            <button type="button" onClick={run.back} aria-disabled={run.pos === 0}>Back</button>
            <button type="button" className="play" onClick={run.playing ? run.pause : run.play} aria-disabled={!run.word}>
              {run.playing ? "Pause" : "Play"}
            </button>
            <button type="button" onClick={run.step} aria-disabled={run.done}>Step</button>
            <button type="button" onClick={run.reset} aria-disabled={run.pos === 0}>Reset</button>
            <label className="speed">
              <span>Speed</span>
              <input type="range" min="0.5" max="3" step="0.5" value={run.speed} onChange={(e) => run.setSpeed(Number(e.target.value))} />
            </label>
            <label className="guess-toggle">
              <input type="checkbox" checked={guessing} onChange={(e) => { setGuessing(e.target.checked); run.reset(); }} />
              <span>Guess first</span>
            </label>
          </div>

          {guessing && !run.done && seen.has(run.word) && (
            <p className="dock-note">You have seen how this one ends. Pick another string to guess.</p>
          )}
          {guessing && !run.done && !seen.has(run.word) && (
            <div className="dock-row guess" role="group" aria-label="Your guess">
              <span>Will it be accepted?</span>
              <button type="button" aria-pressed={guess === true} onClick={() => setGuessed({ word: run.word, accept: true })}>Yes</button>
              <button type="button" aria-pressed={guess === false} onClick={() => setGuessed({ word: run.word, accept: false })}>No</button>
            </div>
          )}

          <Verdict dfa={dfa} run={run} guess={guess} />
          <Now run={run} explanation={explanation} />

          <div className="samples">
            {guessing ? (
              <div><span>Try</span>{chips(mixed)}</div>
            ) : (
              <>
                {examples.accepted.length > 0 && <div><span>Accepted</span>{chips(examples.accepted)}</div>}
                {examples.rejected.length > 0 && <div><span>Rejected</span>{chips(examples.rejected)}</div>}
              </>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
