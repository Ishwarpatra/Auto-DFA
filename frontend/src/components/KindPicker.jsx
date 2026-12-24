// DFA, NFA, PDA or Turing machine.
import { KINDS } from "../machines/engine";

export default function KindPicker({ kind, onPick }) {
  return (
    <div className="kind-picker" role="group" aria-label="Kind of machine">
      {KINDS.map(([id, label]) => (
        <button key={id} type="button" className="sk btn" aria-pressed={kind === id} onClick={() => onPick(id)}>{label}</button>
      ))}
    </div>
  );
}
