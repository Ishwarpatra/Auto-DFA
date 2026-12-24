// Draw a machine by hand, run a word through it, and convert or shrink it. Everything
// here happens in the browser: nothing is sent to the server.
import { useEffect, useMemo, useRef, useState } from "react";
import Board from "../components/Board";
import KindPicker from "../components/KindPicker";
import TopNav from "../components/TopNav";
import WordTree from "../components/WordTree";
import { exampleDoc, keepDraft, readDraft } from "../machines/draft";
import {
  addRule, addState, BLANK, BOTTOM, convert, decide, dropSymbol, EPS, MAX_STATES, MAX_SYMBOLS, NAMES, nextSymbol,
  problemOf, PUSHES, removeArrow, removeState, renameSymbol, setAccept, shrink, symbolTrouble, toDfa, toggleSymbols, wordTree,
} from "../machines/engine";
import { EXAMPLES } from "../machines/examples";

const MAX_DRAWN_WORD = 20;
const STEP_MS = 650;
const TOOLS = [["pencil", "Pencil"], ["move", "Move"], ["erase", "Eraser"]];
const HINTS = {
  pencil: "Click the paper for a state. Drag state to state for an arrow.",
  move: "Drag a state, or use the arrow keys on it.",
  erase: "Click a state or a label to rub it out.",
};
const VERDICTS = { accepted: "Accepted ✓", rejected: "Rejected ✗", loops: "Loops forever ↺", unknown: "Too long to tell" };

export default function DrawPage() {
  const [start] = useState(readDraft);
  const [doc, setDoc] = useState(start.doc);
  const [note, setNote] = useState({ text: start.note, bad: false });
  const [past, setPast] = useState([]);
  const [tool, setTool] = useState("pencil");
  const [view, setView] = useState("machine");
  const [selected, setSelected] = useState(null);
  const [ask, setAsk] = useState(null); // the arrow being written: { f, t }
  const [rule, setRule] = useState({});
  const [pos, setPos] = useState(0);
  const [ran, setRan] = useState(false);
  const [playing, setPlaying] = useState(false);
  const saved = useRef(start.saved); // the last drawing of each kind
  const askRef = useRef(null);
  const { kind, machine, word } = doc;
  const { abc, nodes, edges } = machine;

  useEffect(() => keepDraft({ doc, saved: saved.current, note: "" }), [doc]);

  const tree = useMemo(() => wordTree(kind, machine, word), [kind, machine, word]);
  const answer = useMemo(() => decide(kind, machine, word), [kind, machine, word]);
  const level = Math.min(pos, tree.depth);
  const running = ran || pos > 0;
  const done = running && Boolean(machine.start) && pos >= tree.depth;
  const nowNodes = tree.nodes.filter((n) => n.depth === level);
  const now = nowNodes[0];
  const here = new Set(running ? nowNodes.map((n) => n.at.q) : []);
  const taken = new Set(running && level > 0 ? nowNodes.map((n) => `${n.via.f}>${n.via.t}`) : []);
  const stuck = kind === "dfa" && answer === "rejected" && now && now.at.i < word.length;
  const verdict = done ? (stuck ? "No arrow ✗" : VERDICTS[answer]) : "";

  useEffect(() => {
    if (!playing) return undefined;
    const timer = setTimeout(() => {
      if (pos < tree.depth) setPos(pos + 1);
      else setPlaying(false);
    }, STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, pos, tree]);

  const rewind = () => {
    setPos(0);
    setRan(false);
    setPlaying(false);
  };
  const close = () => {
    setSelected(null);
    setAsk(null);
  };

  useEffect(() => {
    const escape = (e) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);

  // A new arrow box takes the keyboard.
  useEffect(() => {
    askRef.current?.querySelector("button")?.focus();
  }, [ask]);

  // Every edit goes through here, so that Undo can take it back.
  const change = (next, text = "", bad = false) => {
    setPast((list) => [...list.slice(-59), doc]);
    setDoc({ ...doc, ...next });
    setNote({ text, bad });
    close();
    rewind();
  };
  const tell = (text) => setNote({ text, bad: true });

  const undo = () => {
    if (!past.length) return;
    setDoc(past.at(-1));
    setPast(past.slice(0, -1));
    setNote({ text: "", bad: false });
    close();
    rewind();
  };

  const openAsk = (f, t) => {
    if (kind === "tm" && nodes.find((n) => n.id === f).accept) {
      setSelected(null);
      return setNote({ text: `${f} accepts, so the machine stops there. It has no arrows out.`, bad: false });
    }
    const first = abc[0] ?? (kind === "tm" ? BLANK : EPS);
    setRule(kind === "pda" ? { s: first, pop: BOTTOM, push: BOTTOM } : { s: first, write: first, move: "R" });
    setSelected(null);
    setNote({ text: "", bad: false });
    return setAsk({ f, t });
  };

  const erase = (id) => change({ machine: removeState(machine, id) });
  const tap = (id) => {
    if (tool === "erase") return erase(id);
    if (tool !== "pencil") return setSelected(selected === id ? null : id);
    if (selected && selected !== id) return openAsk(selected, id);
    setAsk(null);
    return setSelected(selected === id ? null : id);
  };

  const place = (spot) => {
    if (nodes.length >= MAX_STATES) return tell(`A drawing here has at most ${MAX_STATES} states.`);
    return change({ machine: addState(machine, spot) });
  };
  const paper = (spot) => {
    if (selected || ask) return close();
    if (tool === "pencil") return place(spot);
    return undefined;
  };
  const addOne = () => {
    const spots = [170, 320, 470, 620].flatMap((y) => [150, 370, 590].map((x) => ({ x, y })));
    setTool("pencil");
    setView("machine");
    place(spots.find((p) => nodes.every((n) => Math.hypot(n.x - p.x, n.y - p.y) > 100)) ?? { x: 150, y: 770 });
  };

  // A drag is one edit, however far it goes.
  const nudge = (id, spot, first) => {
    if (first) setPast((list) => [...list.slice(-59), doc]);
    setDoc((d) => ({ ...d, machine: { ...d.machine, nodes: d.machine.nodes.map((n) => (n.id === id ? { ...n, ...spot } : n)) } }));
  };

  const arrow = (f, t) => {
    if (tool === "erase") return change({ machine: removeArrow(machine, f, t) });
    return openAsk(f, t);
  };

  const flip = (symbols) => {
    const result = toggleSymbols(machine, kind, ask.f, ask.t, symbols);
    setPast((list) => [...list.slice(-59), doc]);
    setDoc({ ...doc, machine: result.machine });
    setNote({ text: result.note, bad: false });
    rewind();
  };
  const writeRule = () => {
    const result = addRule(machine, kind, { ...rule, ...ask });
    change({ machine: result.machine }, result.note);
  };

  const pickKind = (to) => {
    if (to === kind) return;
    saved.current[kind] = doc;
    const converted = convert(machine, kind, to);
    setView("machine");
    if (converted) return change({ kind: to, machine: converted.machine }, converted.note);
    const mine = saved.current[to];
    const back = mine && mine.machine.abc.join() === abc.join() ? mine : exampleDoc(to);
    const why = !machine.start || !nodes.length ? "" : `A ${NAMES[kind]} cannot always become a ${NAMES[to]}, so this is ${back === mine ? "your last one" : "an example"}.`;
    return change(back, why);
  };

  const rename = (from, typed) => {
    const to = [...typed].filter((c) => c !== from).at(-1);
    if (!to) return;
    const trouble = symbolTrouble(machine, to);
    if (trouble) return tell(trouble);
    saved.current = {};
    change(renameSymbol(machine, word, from, to), `Renamed ${from} to ${to} in the arrows and the word.`);
  };
  const addSymbol = () => {
    const next = nextSymbol(abc);
    if (abc.length >= MAX_SYMBOLS || !next) return tell(`${MAX_SYMBOLS} symbols is the most here.`);
    const trouble = symbolTrouble(machine, next);
    if (trouble) return tell(trouble);
    saved.current = {};
    return change({ machine: { ...machine, abc: [...abc, next] } });
  };
  const removeSymbol = () => {
    if (abc.length <= 1) return tell("A machine needs at least one symbol.");
    saved.current = {};
    const last = abc.at(-1);
    return change(dropSymbol(machine, word, last), `Removed ${last} from the arrows and the word.`);
  };

  // ---- what is true of this machine ----
  const problem = problemOf(kind, machine);
  const small = kind === "dfa" && !problem ? shrink(machine) : null;
  const good = small ? (small.minimal ? "Smallest DFA ✓" : small.why) : "Ready ✓";
  // the marker always shows what is true; only a refusal takes its place
  const status = note.bad ? note.text : problem || good;
  const warning = note.bad || problem || (small && !small.minimal);
  const hint = (!note.bad && note.text)
    || (view === "tree" && "Each column is one step. ✓ accepts, ✗ is a dead end.")
    || (selected && tool === "pencil" && "Now click where the arrow goes.")
    || HINTS[tool];
  const action = !problem && ((small && !small.minimal && "Make it smallest") || (kind === "nfa" && "Turn into DFA"));
  const act = () => {
    if (kind !== "nfa") return change({ machine: small.machine }, "Smallest DFA ✓ Same words, fewer states.");
    const made = toDfa(machine);
    if (!made) return tell("That DFA would be too big to draw.");
    saved.current.nfa = doc;
    setView("machine");
    return change({ kind: "dfa", machine: made.machine }, made.meaning);
  };

  // ---- the arrow box and the menu of a state ----
  const key = (label, on, pick) => (
    <button key={label} type="button" className="sk btn" aria-pressed={on} onClick={pick}>{label}</button>
  );
  const choices = (title, field, values) => (
    <div className="ask-row" role="group" aria-label={title}>
      <span>{title}</span>
      {values.map((value) => key(value || "nothing", rule[field] === value, () => setRule({ ...rule, [field]: value })))}
    </div>
  );
  const arrowBox = () => {
    const has = (s) => edges.some((e) => e.f === ask.f && e.t === ask.t && e.s === s);
    const tapeSymbols = [...new Set([...abc, "X", "Y", BLANK])];
    return (
      <div ref={askRef} className="sk ask" role="dialog" aria-label={`Arrow from ${ask.f} to ${ask.t}`}>
        <p>{ask.f} → {ask.t}</p>
        {kind === "pda" && (
          <>
            {choices("reads", "s", [...abc, EPS])}
            {choices("takes", "pop", [BOTTOM, "A"])}
            {choices("puts", "push", PUSHES)}
          </>
        )}
        {kind === "tm" && (
          <>
            {choices("reads", "s", tapeSymbols)}
            {choices("writes", "write", tapeSymbols)}
            {choices("moves", "move", ["L", "R"])}
          </>
        )}
        {(kind === "dfa" || kind === "nfa") && (
          <div className="ask-row" role="group" aria-label="reads">
            <span>reads</span>
            {(kind === "nfa" ? [...abc, EPS] : abc).map((s) => key(s, has(s), () => flip([s])))}
            {abc.length > 1 && !abc.every(has) && <button type="button" className="sk btn" onClick={() => flip(abc)}>all</button>}
          </div>
        )}
        <div className="ask-row">
          {(kind === "pda" || kind === "tm") && <button type="button" className="sk btn is-main" onClick={writeRule}>Add arrow</button>}
          <button type="button" className="sk btn" onClick={close}>Done</button>
        </div>
      </div>
    );
  };
  const stateMenu = (node) => (
    <div className="sk ask" role="dialog" aria-label={`State ${node.id}`}>
      <p>{node.id}: now click where the arrow goes</p>
      <div className="ask-row">
        {key("Start", machine.start === node.id, () => change({ machine: { ...machine, start: node.id } }))}
        {key("Accept", node.accept, () => {
          const result = setAccept(machine, kind, node.id, !node.accept);
          change({ machine: result.machine }, result.note);
        })}
        <button type="button" className="sk btn" onClick={() => openAsk(node.id, node.id)}>Loop</button>
        <button type="button" className="sk btn" onClick={() => erase(node.id)}>Remove</button>
      </div>
    </div>
  );

  let popup = null;
  const at = (id) => nodes.find((n) => n.id === id);
  if (ask && at(ask.f) && at(ask.t)) {
    popup = { x: (at(ask.f).x + at(ask.t).x) / 2, y: (at(ask.f).y + at(ask.t).y) / 2, content: arrowBox() };
  } else if (selected && tool === "pencil" && at(selected)) {
    popup = { x: at(selected).x, y: at(selected).y, content: stateMenu(at(selected)) };
  }

  // ---- the word, or the tape ----
  let tape = [...word].map((c, i) => ({ c, mark: running && now && i === now.at.i - 1 }));
  if (kind === "tm" && running && now) {
    const cells = now.at.tape.slice();
    while (cells.length <= now.at.head) cells.push(BLANK);
    tape = cells.map((c, i) => ({ c, mark: i === now.at.head }));
  }
  const type = (next) => {
    setDoc({ ...doc, word: next });
    setNote({ text: "", bad: false });
    rewind();
  };

  return (
    <div className="app-container draw">
      <TopNav current="draw">
        <KindPicker kind={kind} onPick={pickKind} />
        <div className="symbols" role="group" aria-label="Symbols">
          <span>Symbols</span>
          {abc.map((c, i) => (
            // the key follows the place, so that the box keeps the keyboard while renaming
            <input key={i} className="sk" value={c} aria-label={`Symbol ${i + 1}, ${c}. Type to rename it`} spellCheck="false" autoComplete="off" onFocus={(e) => e.target.select()} onChange={(e) => rename(c, e.target.value)} />
          ))}
          <button type="button" className="sk btn" onClick={addSymbol} aria-label="Add a symbol">+</button>
          <button type="button" className="sk btn" onClick={removeSymbol} aria-label={`Remove symbol ${abc.at(-1)}`}>−</button>
        </div>
      </TopNav>
      <h1 className="visually-hidden">Draw a {NAMES[kind]}</h1>

      <div className="examples-section draw-examples">
        <span className="section-label">Try</span>
        {EXAMPLES[kind].map((x, i) => (
          <button key={x.label} type="button" className="example-chip sk" onClick={() => { setView("machine"); change(exampleDoc(kind, i), x.about); }}>{x.label}</button>
        ))}
      </div>

      <div className="draw-work">
        {view === "machine" && (
          <div className="tools" role="group" aria-label="Drawing tools">
            <button type="button" className="sk btn" onClick={addOne}>Add state</button>
            {TOOLS.map(([id, label]) => (
              <button key={id} type="button" className="sk btn" aria-pressed={tool === id} onClick={() => { setTool(id); close(); }}>{label}</button>
            ))}
            <button type="button" className="sk btn" onClick={undo} aria-disabled={!past.length}>Undo</button>
            <button type="button" className="sk btn" onClick={() => change({ machine: { abc, nodes: [], edges: [], start: null } })}>New page</button>
          </div>
        )}
        <div className="draw-sheet">
          <div className="view-bar">
            <div className="kind-picker" role="group" aria-label="View">
              <button type="button" className="sk btn" aria-pressed={view === "machine"} onClick={() => setView("machine")}>Machine</button>
              <button type="button" className="sk btn" aria-pressed={view === "tree"} onClick={() => { close(); setView("tree"); }}>Word tree</button>
            </div>
            <p className="hint" aria-live="polite">{hint}</p>
            <p className={`status push${warning ? " is-warning" : ""}`} role="status">{status}</p>
            {action && <button type="button" className="sk btn is-main" onClick={act}>{action}</button>}
          </div>
          {view === "machine" ? (
            <Board
              kind={kind} machine={machine} here={here} taken={taken} tool={tool} selected={selected} popup={popup}
              onTap={tap} onSpot={paper} onDraw={openAsk} onArrow={arrow} onMove={nudge} onRemove={erase}
            />
          ) : (
            <div className="canvas-frame">
              <WordTree kind={kind} tree={tree} word={word} level={running ? level : null} verdict={VERDICTS[answer]} />
            </div>
          )}
        </div>
      </div>

      <section className="sk run-bar" aria-label="Run a word">
        <div className="run-word">
          <span className="section-label">{kind === "tm" ? "Tape" : "Word"}</span>
          <ol className="tape" aria-label={`${kind === "tm" ? "Tape" : "Word"}: ${tape.map((cell) => cell.c).join("") || "empty"}`}>
            {tape.map((cell, i) => <li key={i} className={cell.mark ? "is-now" : undefined}>{cell.c}</li>)}
            {!tape.length && <li className="tape-empty">empty</li>}
          </ol>
          {abc.map((c) => (
            <button key={c} type="button" className="sk btn" aria-label={`Type ${c}`} onClick={() => { if (word.length < MAX_DRAWN_WORD) type(word + c); else tell(`A word here has at most ${MAX_DRAWN_WORD} symbols.`); }}>{c}</button>
          ))}
          <button type="button" className="sk btn" aria-label="Delete last symbol" onClick={() => type(word.slice(0, -1))}>⌫</button>
          {kind === "pda" && now && <span className="stack">Stack {now.at.stack || "empty"}</span>}
        </div>
        <strong className={`run-verdict${answer === "accepted" ? " is-accepted" : ""}`} role="status">{verdict}</strong>
        <div className="run-buttons">
          <button type="button" className="sk btn" aria-disabled={!pos} onClick={() => { setPlaying(false); setPos(Math.max(0, level - 1)); }}>Back</button>
          <button type="button" className="sk btn" onClick={() => { setPlaying(false); close(); setRan(true); setPos(Math.min(tree.depth, level + 1)); }}>Step</button>
          <button
            type="button"
            className="sk btn is-main run-play"
            onClick={() => {
              if (playing) return setPlaying(false);
              close();
              setRan(true);
              setPos(0);
              return setPlaying(true);
            }}
          >{playing ? "Pause" : "Play ▶"}</button>
        </div>
      </section>
    </div>
  );
}
