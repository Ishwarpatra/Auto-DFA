// What moves over a drawing during a run: a ring around the current state and a dot
// that crosses the arrow being taken. It only reads the drawing's own paths.
import { useEffect, useRef } from "react";

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export default function RunLayer({ svgRef, layout, run }) {
  const dotRef = useRef(null);
  const { beat, moved, taken, travelMs } = run;
  const edge = taken && `${taken.src}->${taken.dest}`;

  useEffect(() => {
    const dot = dotRef.current;
    const path = moved && edge && !reducedMotion()
      ? svgRef.current?.querySelector(`path.dfa-edge[data-edge="${CSS.escape(edge)}"]`)
      : null;
    if (!path) return undefined;
    const length = path.getTotalLength();
    const started = performance.now();
    let frame;
    const move = (now) => {
      const t = Math.min(1, (now - started) / travelMs);
      const at = path.getPointAtLength(length * (t < 0.5 ? 2 * t * t : 1 - 2 * (1 - t) ** 2));
      dot.setAttribute("transform", `translate(${at.x} ${at.y})`);
      dot.style.display = t < 1 ? "" : "none";
      if (t < 1) frame = requestAnimationFrame(move);
    };
    move(started);
    return () => {
      cancelAnimationFrame(frame);
      dot.style.display = "none";
    };
    // travelMs is left out: a change of speed must not send the same dot again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [beat, moved, edge, svgRef]);

  const node = layout.nodes.find(({ id }) => id === run.current);
  return (
    <g className="run-layer" aria-hidden="true">
      {node && <circle key={`${beat} ${node.id}`} className={moved ? "run-ring is-arriving" : "run-ring"} cx={node.x} cy={node.y} r={node.r + 7} />}
      <g ref={dotRef} className="run-dot" style={{ display: "none" }}>
        <circle r="13" />
        <text y="5" textAnchor="middle">{taken?.symbol}</text>
      </g>
    </g>
  );
}
