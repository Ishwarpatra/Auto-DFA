// The word tree: every way the machine can read the word, one column for each step.
import { useEffect, useMemo, useRef } from "react";
import { BLANK } from "../machines/engine";

const ROW = 74;

const tapeText = ({ tape, head }) => {
  const cells = tape.map((c, i) => (i === head ? `[${c}]` : c)).join("");
  return head >= tape.length ? `${cells}[${BLANK}]` : cells;
};

const subtitle = (kind, word, at) => {
  if (kind === "pda") return `stack ${at.stack || "empty"}`;
  if (kind === "tm") return tapeText(at);
  return at.i ? `read ${word.slice(0, at.i)}` : "start";
};

// Leaves take a row each; a parent sits between its first and last child.
function rows(nodes) {
  const at = [];
  let next = 0;
  const place = (i) => {
    const { kids } = nodes[i];
    if (!kids.length) at[i] = next++;
    else {
      kids.forEach(place);
      at[i] = (at[kids[0]] + at[kids.at(-1)]) / 2;
    }
  };
  if (nodes.length) place(0);
  return { at, count: next };
}

export default function WordTree({ kind, tree, word, level, verdict }) {
  const boxRef = useRef(null);
  const { at, count } = useMemo(() => rows(tree.nodes), [tree]);
  const shown = level === null ? tree.nodes : tree.nodes.filter((n) => n.depth <= level);
  const subs = tree.nodes.map((n) => subtitle(kind, word, n.at));
  const widest = Math.max(56, ...subs.map((s) => s.length * 8 + 18));
  const column = widest + (kind === "tm" ? 80 : 56);
  const x = (n) => 24 + widest / 2 + n.depth * column;
  const y = (n) => 40 + at[n.id] * ROW;
  const width = 48 + widest + tree.depth * column;
  const height = 80 + Math.max(0, count - 1) * ROW;
  const front = level === null ? null : tree.nodes.find((n) => n.depth === level);
  const focusX = front ? x(front) : null;
  const focusY = front ? y(front) : null;

  // keep the step being shown in sight
  useEffect(() => {
    const box = boxRef.current;
    if (!box || focusX === null) return;
    box.scrollLeft = Math.max(0, focusX - box.clientWidth + 160);
    box.scrollTop = Math.max(0, focusY - box.clientHeight / 2);
  }, [focusX, focusY]);

  return (
    <div ref={boxRef} className="word-tree" tabIndex={0} role="group" aria-label="Word tree">
      <svg width={width} height={height} role="img" aria-label={`Word tree for ${word || "the empty word"}: ${tree.nodes.length} steps. ${verdict}`}>
        {shown.filter((n) => n.parent !== null).map((n) => {
          const p = tree.nodes[n.parent];
          const x1 = x(p) + widest / 2;
          const x2 = x(n) - widest / 2;
          const mid = (x1 + x2) / 2;
          const lit = level !== null && n.depth === level;
          return (
            <g key={n.id} className={lit ? "tree-edge is-lit" : "tree-edge"}>
              <path d={`M ${x1} ${y(p)} C ${mid} ${y(p)}, ${mid} ${y(n)}, ${x2} ${y(n)}`} />
              <text x={mid} y={(y(p) + y(n)) / 2 - 4} textAnchor="middle">
                {kind === "tm" ? `${n.via.s}→${n.via.write}` : n.via.s}
              </text>
            </g>
          );
        })}
        {shown.map((n) => {
          const mark = n.ok ? "✓" : n.again ? "↺" : n.cut ? "…" : n.kids.length ? "" : "✗";
          const lit = level !== null && n.depth === level;
          return (
            <g key={n.id} className={`tree-node${lit ? " is-lit" : ""}${n.ok ? " is-ok" : ""}`}>
              <rect x={x(n) - widest / 2} y={y(n) - 30} width={widest} height="60" rx="14" />
              <text x={x(n)} y={y(n) - 4} textAnchor="middle" className="tree-state">
                {n.at.q} <tspan>{mark}</tspan>
              </text>
              <text x={x(n)} y={y(n) + 19} textAnchor="middle" className="tree-sub">{subs[n.id]}</text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
