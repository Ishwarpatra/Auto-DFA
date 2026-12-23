import { listable, transitionRows } from "../diagramLayout";

// The machine as a plain table, start state first. It reads the same
// dfa.transitions as the drawing.
export default function TransitionList({ dfa }) {
  if (!listable(dfa)) {
    return <p className="transition-note">Too many transitions to list.</p>;
  }
  const rows = transitionRows(dfa);
  return (
    <details className="transition-list" open>
      <summary>Transitions ({rows.length})</summary>
      <div className="transition-scroll" tabIndex={0} role="region" aria-label="Transition table">
        <table>
          <thead>
            <tr><th scope="col">From</th><th scope="col">Symbol</th><th scope="col">To</th></tr>
          </thead>
          <tbody>
            {rows.map(({ from, symbol, to }, i) => (
              <tr key={`${from} ${symbol}`} className={i && rows[i - 1].from !== from ? "next-state" : undefined}>
                <td>{from}</td><td>{symbol}</td><td>{to}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
