import { useEffect, useId, useMemo, useRef, useState } from "react";
import { clampView, describeDfa, layoutDiagram, pickLayout, viewBoxFor } from "../diagramLayout";

// Color palette for nodes
const NODE_COLORS = {
  start: { fill: "#7ec8e3", stroke: "#4a90d9", text: "#1a365d" },
  accept: { fill: "#c4b5fd", stroke: "#8b5cf6", text: "#4c1d95" },
  regular: { fill: "#e2e8f0", stroke: "#94a3b8", text: "#334155" },
  dead: { fill: "#fecaca", stroke: "#ef4444", text: "#991b1b" },
};

const HOME = { zoom: 1, panX: 0, panY: 0 };
const ZOOM_STEP = 1.2;

function nodeColors(id, dfa) {
  if (id.toLowerCase().includes("dead")) return NODE_COLORS.dead;
  if (dfa.accept_states.includes(id)) return NODE_COLORS.accept;
  if (id === dfa.start_state) return NODE_COLORS.start;
  return NODE_COLORS.regular;
}

// The drawing itself, with zoom and pan. Canvas mounts a new one for every result,
// so each result starts at the default view.
export default function Diagram({ dfa, panelRef }) {
  const svgRef = useRef(null);
  const controlsRef = useRef(null);
  const dragRef = useRef(null);
  const [canvas, setCanvas] = useState(null); // size and covered areas, in pixels
  const [view, setView] = useState(HOME);
  const [isPanning, setIsPanning] = useState(false);
  const descriptionId = useId();

  const layouts = useMemo(() => [layoutDiagram(dfa), layoutDiagram(dfa, { vertical: true })], [dfa]);
  const layout = canvas && pickLayout(...layouts, canvas, canvas.obstacles);
  const viewBox = layout && viewBoxFor(layout.bounds, canvas, canvas.obstacles, view);

  useEffect(() => {
    const svg = svgRef.current;
    const overlays = [panelRef.current, controlsRef.current];
    const observer = new ResizeObserver(() => {
      const box = svg.getBoundingClientRect();
      if (!box.width || !box.height) return;
      const obstacles = overlays.filter(Boolean).map((element) => {
        const r = element.getBoundingClientRect();
        return { left: r.left - box.left, top: r.top - box.top, right: r.right - box.left, bottom: r.bottom - box.top };
      });
      setCanvas({ width: box.width, height: box.height, obstacles });
    });
    [svg, ...overlays].filter(Boolean).forEach((element) => observer.observe(element));
    return () => observer.disconnect();
  }, [panelRef]);

  const bounds = layout?.bounds;
  const change = (next) => {
    if (bounds) setView((current) => clampView(next(current), bounds));
  };
  const zoomBy = (factor) => change((v) => ({ ...v, zoom: v.zoom * factor }));

  // Wheel zoom needs a non-passive listener to be allowed to call preventDefault().
  useEffect(() => {
    const svg = svgRef.current;
    const onWheel = (e) => {
      if (!bounds) return;
      e.preventDefault();
      const factor = e.deltaY > 0 ? 1 / ZOOM_STEP : ZOOM_STEP;
      setView((v) => clampView({ ...v, zoom: v.zoom * factor }, bounds));
    };
    svg.addEventListener("wheel", onWheel, { passive: false });
    return () => svg.removeEventListener("wheel", onWheel);
  }, [bounds]);

  const handlePointerDown = (e) => {
    if (!e.isPrimary || e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { x: e.clientX, y: e.clientY };
    setIsPanning(true);
  };
  const handlePointerMove = (e) => {
    const from = dragRef.current;
    if (!from || !e.isPrimary || !viewBox) return;
    const unitsPerPixel = viewBox.width / canvas.width;
    const dx = (e.clientX - from.x) * unitsPerPixel;
    const dy = (e.clientY - from.y) * unitsPerPixel;
    dragRef.current = { x: e.clientX, y: e.clientY };
    change((v) => ({ ...v, panX: v.panX - dx, panY: v.panY - dy }));
  };
  const handlePointerEnd = () => {
    dragRef.current = null;
    setIsPanning(false);
  };

  const handleKeyDown = (e) => {
    if (e.key === "+" || e.key === "=") zoomBy(ZOOM_STEP);
    if (e.key === "-") zoomBy(1 / ZOOM_STEP);
    if (e.key === "0") setView(HOME);
  };

  return (
    <>
      <svg
        ref={svgRef}
        className="dfa-svg"
        viewBox={viewBox ? `${viewBox.x} ${viewBox.y} ${viewBox.width} ${viewBox.height}` : undefined}
        role="img"
        aria-label={`DFA diagram with ${dfa.states.length} states, alphabet: ${dfa.alphabet.join(", ")}`}
        aria-describedby={descriptionId}
        tabIndex={0}
        onKeyDown={handleKeyDown}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerEnd}
        onPointerCancel={handlePointerEnd}
        style={{ cursor: isPanning ? "grabbing" : "grab" }}
      >
        <defs>
          <marker id="arrow" markerUnits="userSpaceOnUse" markerWidth="13" markerHeight="11" refX="11" refY="5.5" orient="auto">
            <path d="M 0 0 L 12 5.5 L 0 11 L 3 5.5 Z" fill="#1e293b" />
          </marker>
        </defs>
        {layout && <Drawing dfa={dfa} layout={layout} />}
      </svg>

      {/* The transitions in words, read by screen readers but not shown */}
      <ul id={descriptionId} className="visually-hidden">
        {describeDfa(dfa).map((line, i) => <li key={i}>{line}</li>)}
      </ul>

      {/* Zoom Controls Overlay */}
      <div ref={controlsRef} className="zoom-controls" role="toolbar" aria-label="Zoom controls">
        <button onClick={() => zoomBy(ZOOM_STEP)} aria-label="Zoom in" title="Zoom in">+</button>
        <button onClick={() => zoomBy(1 / ZOOM_STEP)} aria-label="Zoom out" title="Zoom out">−</button>
        <button onClick={() => setView(HOME)} aria-label="Reset zoom" title="Reset zoom">⟲</button>
      </div>
    </>
  );
}

function Drawing({ dfa, layout }) {
  const { nodes, edges, startArrow } = layout;
  return (
    <g fontFamily="Inter, 'Segoe UI', system-ui, sans-serif">
      {edges.map((edge) => (
        <path
          key={`${edge.src}->${edge.dest}`}
          className="dfa-edge"
          d={edge.d}
          fill="none"
          stroke="#334155"
          strokeWidth="2"
          markerEnd="url(#arrow)"
        />
      ))}

      <line
        x1={startArrow.from.x} y1={startArrow.from.y} x2={startArrow.to.x} y2={startArrow.to.y}
        stroke="#1e293b" strokeWidth="2" markerEnd="url(#arrow)"
      />
      <text x={startArrow.text.x} y={startArrow.text.y + 4} textAnchor="middle" fontSize="12" fontWeight="700" fill="#475569">START</text>

      {nodes.map(({ id, x, y, r, fontSize }) => {
        const colors = nodeColors(id, dfa);
        return (
          <g key={id}>
            <circle cx={x} cy={y} r={r} fill={colors.fill} stroke={colors.stroke} strokeWidth="2.5" />
            {dfa.accept_states.includes(id) && <circle cx={x} cy={y} r={r - 5} fill="none" stroke={colors.stroke} strokeWidth="2" />}
            <text x={x} y={y + fontSize / 3} textAnchor="middle" fontSize={fontSize} fontWeight="800" fill={colors.text}>{id}</text>
          </g>
        );
      })}

      {/* Labels last, each centred on its own arrow, so nothing covers a symbol */}
      {edges.map(({ src, dest, label }) => (
        <g key={`${src}->${dest}`}>
          <rect x={label.x - label.w / 2} y={label.y - label.h / 2} width={label.w} height={label.h} rx="6" fill="white" stroke="#475569" strokeWidth="1.5" />
          <text textAnchor="middle" fontSize="15" fontWeight="800" fill="#0f172a">
            {label.lines.map((line, i) => (
              <tspan key={i} x={label.x} y={label.y + 5 + (i - (label.lines.length - 1) / 2) * 18}>{line}</tspan>
            ))}
          </text>
        </g>
      ))}
    </g>
  );
}
