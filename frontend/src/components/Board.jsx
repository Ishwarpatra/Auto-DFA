// The sheet a machine is drawn on. Pointer: press the paper for a state, drag from
// state to state for an arrow. Keyboard: Tab to a state, then Enter, Delete or the
// arrow keys.
import { useEffect, useRef, useState } from "react";
import { arrows, loopBelow, startArrow } from "../machines/arrows";
import { sketchCircle } from "../sketch";

const HIT = 42; // how near a state's middle counts as on it
const SLOP = 6; // movement before a press becomes a drag
const SMALLEST = 0.75; // the drawing is never scaled below this; it scrolls instead
const NUDGE = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] };

const clampSpot = (p) => ({ x: Math.round(Math.max(110, p.x)), y: Math.round(Math.max(130, p.y)) });

function State({ node, start, here, selected, label, onKeyDown, onTap }) {
  const { id, x, y, accept } = node;
  return (
    <g
      className={`board-state${here ? " is-here" : ""}`}
      transform={`translate(${x} ${y})`}
      tabIndex={0}
      role="button"
      aria-label={label ?? [`State ${id}`, accept && "accept", start && "start"].filter(Boolean).join(", ")}
      aria-pressed={selected}
      onKeyDown={onKeyDown}
      // a screen reader's click has no pointer behind it
      onClick={(e) => { if (e.detail === 0) onTap(); }}
    >
      <circle r="34" />
      <path d={sketchCircle(35, id)} />
      <path className="ghost" d={sketchCircle(35, `${id}b`)} />
      {accept && <path d={sketchCircle(28, `${id}a`)} />}
      {selected && <circle className="halo" r="45" />}
      <text y="9">{id}</text>
    </g>
  );
}

export default function Board({ kind, machine, here, taken, tool, selected, popup, onTap, onSpot, onDraw, onArrow, onMove, onRemove }) {
  const frameRef = useRef(null);
  const svgRef = useRef(null);
  const press = useRef(null);
  const [frame, setFrame] = useState({ width: 680, height: 420 });
  const [band, setBand] = useState(null); // the line being drawn from a state
  const [held, setHeld] = useState(null); // the scale while a state is being dragged

  useEffect(() => {
    const element = frameRef.current;
    const observer = new ResizeObserver(() => {
      const { clientWidth: width, clientHeight: height } = element;
      if (width && height) setFrame({ width, height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const { nodes, start } = machine;
  const needWidth = Math.max(0, ...nodes.map((n) => n.x + 90));
  const needHeight = Math.max(0, ...nodes.map((n) => n.y + (loopBelow(machine, n) ? 150 : 80)));
  // shrink to show the whole drawing, but not under a state that is being dragged
  const fit = Math.max(SMALLEST, Math.min(1, frame.width / needWidth, frame.height / needHeight));
  const scale = held ?? fit;
  const width = Math.max(needWidth, frame.width / scale);
  const height = Math.max(needHeight, frame.height / scale);

  const pointOf = (e) => {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svgRef.current.getScreenCTM().inverse());
    return { x: p.x, y: p.y };
  };
  const stateAt = (p) => nodes.find((n) => Math.hypot(n.x - p.x, n.y - p.y) < HIT);

  const down = (e) => {
    if (!e.isPrimary || e.button !== 0 || e.target.closest("[data-arrow]")) return;
    const p = pointOf(e);
    press.current = { id: stateAt(p)?.id ?? null, x: e.clientX, y: e.clientY, moved: false };
  };
  const move = (e) => {
    const from = press.current;
    if (!from || !e.isPrimary) return;
    if (e.buttons === 0) return up(e);
    if (!from.moved && Math.hypot(e.clientX - from.x, e.clientY - from.y) < SLOP) return;
    const first = !from.moved;
    from.moved = true;
    if (!from.id) return;
    if (first) {
      e.currentTarget.setPointerCapture(e.pointerId);
      setHeld(scale);
    }
    if (tool === "move") onMove(from.id, clampSpot(pointOf(e)), first);
    if (tool === "pencil") setBand({ from: from.id, ...pointOf(e) });
  };
  const up = (e) => {
    const from = press.current;
    press.current = null;
    setBand(null);
    setHeld(null);
    if (!from) return;
    const p = pointOf(e);
    if (!from.moved) {
      if (from.id) onTap(from.id);
      else onSpot(clampSpot(p));
    } else if (tool === "pencil" && from.id) {
      const to = stateAt(p);
      if (to && to.id !== from.id) onDraw(from.id, to.id);
    }
  };
  const cancel = () => {
    press.current = null;
    setBand(null);
    setHeld(null);
  };

  const keys = (id) => (e) => {
    const node = nodes.find((n) => n.id === id);
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      onTap(id);
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      onRemove(id);
    } else if (NUDGE[e.key]) {
      e.preventDefault();
      const [dx, dy] = NUDGE[e.key];
      onMove(id, clampSpot({ x: node.x + dx, y: node.y + dy }), !e.repeat);
    }
  };

  const first = nodes.find((n) => n.id === start);
  const startStroke = first && startArrow(first);
  const banded = band && nodes.find((n) => n.id === band.from);
  const editable = tool === "pencil" || tool === "erase";
  // where the popup goes: above its point when there is room, else below
  const above = popup && popup.y * scale > 250;
  const half = Math.min(230, (width * scale) / 2);

  return (
    <div ref={frameRef} className="canvas-frame board">
      <div className="board-sheet" style={{ width: width * scale, height: height * scale }}>
        <svg
          ref={svgRef}
          className={`board-svg is-${tool}`}
          width={width * scale}
          height={height * scale}
          viewBox={`0 0 ${width} ${height}`}
          role="group"
          aria-label={`Drawing of a machine with ${nodes.length} states`}
          onPointerDown={down}
          onPointerMove={move}
          onPointerUp={up}
          onPointerCancel={cancel}
        >
          {arrows(kind, machine).map((arrow) => (
            <g key={arrow.key} className={`board-arrow${taken.has(arrow.key) ? " is-taken" : ""}`} aria-hidden="true">
              <path d={arrow.d} />
              <path className="ghost" d={arrow.ghost} />
              <path d={arrow.head} />
            </g>
          ))}
          {startStroke && (
            <g className="board-arrow is-start" aria-hidden="true">
              <path d={startStroke.d} />
              <path d={startStroke.head} />
            </g>
          )}
          {banded && <line className="board-band" x1={banded.x} y1={banded.y} x2={band.x} y2={band.y} />}
          {nodes.map((node) => (
            <State
              key={node.id}
              node={node}
              start={node.id === start}
              here={here.has(node.id)}
              selected={selected === node.id}
              onTap={() => onTap(node.id)}
              onKeyDown={keys(node.id)}
            />
          ))}
          {/* labels last, so that nothing covers a symbol */}
          {arrows(kind, machine).map(({ key, f, t, label, name }) => {
            const wide = Math.max(...label.lines.map((line) => line.length)) * (label.lines[0].length > 3 ? 9 : 11) + 16;
            const tall = label.lines.length * 24 + 4;
            const pick = () => onArrow(f, t);
            const target = 44 / scale; // 44 pixels on screen, however far the board is scaled
            return (
              <g
                key={key}
                data-arrow={key}
                className={`board-label${taken.has(key) ? " is-taken" : ""}`}
                role={editable ? "button" : "img"}
                tabIndex={editable ? 0 : undefined}
                aria-label={name}
                onClick={editable ? pick : undefined}
                onKeyDown={editable ? (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } } : undefined}
              >
                {/* a finger-sized target around a small label */}
                <rect className="board-hit" x={label.x - Math.max(wide, target) / 2} y={label.y - Math.max(tall, target) / 2} width={Math.max(wide, target)} height={Math.max(tall, target)} />
                <rect x={label.x - wide / 2} y={label.y - tall / 2} width={wide} height={tall} rx="8" />
                <text textAnchor="middle">
                  {label.lines.map((line, i) => (
                    <tspan key={i} x={label.x} y={label.y + 7 + (i - (label.lines.length - 1) / 2) * 24}>{line}</tspan>
                  ))}
                </text>
              </g>
            );
          })}
        </svg>
        {popup && (
          <div
            className="board-popup"
            style={{
              left: Math.max(half, Math.min(width * scale - half, popup.x * scale)),
              top: above ? popup.y * scale - 46 : popup.y * scale + 50,
              transform: above ? "translate(-50%, -100%)" : "translate(-50%, 0)",
            }}
          >
            {popup.content}
          </div>
        )}
      </div>
    </div>
  );
}
