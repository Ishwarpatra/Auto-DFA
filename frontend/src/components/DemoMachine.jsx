// A small working machine on the front page. It is real output of the generator,
// kept in demo.json and checked against it by the backend tests.
import { useEffect, useRef } from "react";
import demo from "../demo.json";
import Diagram from "./Diagram";
import useRun from "./useRun";

export default function DemoMachine() {
  const noPanel = useRef(null);
  const run = useRun(demo.dfa, "1001");
  const { play } = run;

  // Runs once to show what happens, then waits for the visitor.
  const started = useRef(false);
  useEffect(() => {
    const timer = setTimeout(() => {
      if (started.current) return;
      started.current = true;
      play();
    }, 900);
    return () => clearTimeout(timer);
  }, [play]);

  const accepted = demo.dfa.accept_states.includes(run.current);
  const read = run.word.slice(0, run.pos);
  const touched = () => { started.current = true; };

  return (
    <figure className="demo">
      <figcaption>Strings that contain <b>01</b>. Feed it symbols.</figcaption>
      <div className="demo-canvas">
        <Diagram dfa={demo.dfa} panelRef={noPanel} run={run} still />
      </div>
      <p className={accepted ? "verdict is-accepted" : "verdict is-rejected"} role="status">
        Read <b>{read || "nothing yet"}</b>: <strong>{accepted ? "✓ accepted" : "✕ not accepted"}</strong>
      </p>
      <div className="demo-keys">
        {demo.dfa.alphabet.map((symbol) => (
          <button key={symbol} type="button" onClick={() => { touched(); run.feed(symbol); }} aria-label={`Read ${symbol}`}>{symbol}</button>
        ))}
        <button type="button" className="quiet" onClick={() => { touched(); run.load(""); }}>Start over</button>
      </div>
    </figure>
  );
}
