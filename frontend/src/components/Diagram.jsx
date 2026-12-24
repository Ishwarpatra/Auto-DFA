import { useEffect, useId, useMemo, useRef, useState } from "react";
import { clampView, describeDfa, layoutDiagram, pickLayout, traced, viewBoxFor } from "../diagramLayout";

// Color palette for nodes
const NODE_COLORS = {
  start: { fill: "#7ec8e3", stroke: "#4a90d9", text: "#1a365d" },
  accept: { fill: "#c4b5fd", stroke: "#8b5cf6", text: "#4c1d95" },
  regular: { fill: "#e2e8f0", stroke: "#94a3b8", text: "#334155" },
  dead: { fill: "#fecaca", stroke: "#ef4444", text: "#991b1b" },
};

const HOME = { zoom: 1, panX: 0, panY: 0 };
const ZOOM_STEP = 1.2;
const DRAG_START = 3; // pixels of movement before a press becomes a drag

function nodeColors(id, dfa) {
  if (id.toLowerCase().includes("dead")) return NODE_COLORS.dead;
  if (dfa.accept_states.includes(id)) return NODE_COLORS.accept;
  if (id === dfa.start_state) return NODE_COLORS.start;
  return NODE_COLORS.regular;
}

// The arrowheads, used on screen and in the downloaded picture. Each diagram on a
// page passes its own `prefix`, so that no two share an id.
export function Markers({ prefix = "" }) {
  return (
    <defs>
      {[["arrow", "#1e293b"], ["arrow-on", "#1d4ed8"]].map(([id, fill]) => (
        <marker key={id} id={prefix + id} markerUnits="userSpaceOnUse" markerWidth="13" markerHeight="11" refX="11" refY="5.5" orient="auto">
          <path d="M 0 0 L 12 5.5 L 0 11 L 3 5.5 Z" fill={fill} />
        </marker>
      ))}
    </defs>
  );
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
  const [hovered, setHovered] = useState(null); // { state } or { src, dest }
  const [focused, setFocused] = useState(null);
  const descriptionId = useId();
  const prefix = useId().replace(/\W/g, ""); // goes inside url(#...)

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
    dragRef.current = { x: e.clientX, y: e.clientY, moved: false };
  };
  const handlePointerMove = (e) => {
    const from = dragRef.current;
    if (!from || !e.isPrimary || !viewBox) return;
    if (e.buttons === 0) return handlePointerEnd();
    if (!from.moved) {
      // A click or tap must still reach the state or arrow under it, so wait for movement.
      if (Math.hypot(e.clientX - from.x, e.clientY - from.y) < DRAG_START) return;
      e.currentTarget.setPointerCapture(e.pointerId);
      setIsPanning(true);
    }
    const unitsPerPixel = viewBox.width / canvas.width;
    const dx = (e.clientX - from.x) * unitsPerPixel;
    const dy = (e.clientY - from.y) * unitsPerPixel;
    dragRef.current = { x: e.clientX, y: e.clientY, moved: true };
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
    if (e.key === "Escape") e.target.blur();
  };

  const highlight = layout && traced(layout.edges, hovered ?? focused);
  // Props that make a state or arrow traceable by mouse, touch and keyboard.
  const tracing = (target) => ({
    onPointerEnter: () => setHovered(target),
    onPointerLeave: () => setHovered(null),
    onFocus: () => setFocused(target),
    onBlur: () => setFocused(null),
  });

  return (
    <>
      <svg
        ref={svgRef}
        className="dfa-svg"
        viewBox={viewBox ? `${viewBox.x} ${viewBox.y} ${viewBox.width} ${viewBox.height}` : undefined}
        role="group"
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
        <Markers prefix={prefix} />
        {layout && <Drawing dfa={dfa} layout={layout} highlight={highlight} tracing={tracing} prefix={prefix} />}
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

export function Drawing({ dfa, layout, highlight, tracing, prefix = "" }) {
  const { nodes, edges, startArrow } = layout;
  // "is-on" for what is being traced, "is-dim" for everything else.
  const mark = (on) => (highlight ? (on ? " is-on" : " is-dim") : "");
  const keyOf = ({ src, dest }) => `${src}->${dest}`;

  // States come first so that Tab visits them first; no arrow crosses a state.
  return (
    <g fontFamily="Inter, 'Segoe UI', system-ui, sans-serif">
      {nodes.map(({ id, x, y, r, fontSize }) => {
        const colors = nodeColors(id, dfa);
        const kind = [id === dfa.start_state && "start", dfa.accept_states.includes(id) && "accepting"].filter(Boolean);
        return (
          <g
            key={id}
            className={`dfa-item dfa-state${mark(highlight?.states.has(id))}`}
            tabIndex={0}
            role="img"
            aria-label={[`State ${id}`, ...kind].join(", ")}
            {...tracing({ state: id })}
          >
            <circle cx={x} cy={y} r={r} fill={colors.fill} stroke={colors.stroke} strokeWidth="2.5" />
            {dfa.accept_states.includes(id) && <circle cx={x} cy={y} r={r - 5} fill="none" stroke={colors.stroke} strokeWidth="2" />}
            <text x={x} y={y + fontSize / 3} textAnchor="middle" fontSize={fontSize} fontWeight="800" fill={colors.text}>{id}</text>
          </g>
        );
      })}

      <g className={`dfa-item${mark(highlight?.states.has(dfa.start_state))}`}>
        <line
          x1={startArrow.from.x} y1={startArrow.from.y} x2={startArrow.to.x} y2={startArrow.to.y}
          stroke="#1e293b" strokeWidth="2" markerEnd={`url(#${prefix}arrow)`}
        />
        <text x={startArrow.text.x} y={startArrow.text.y + 4} textAnchor="middle" fontSize="12" fontWeight="700" fill="#475569">START</text>
      </g>

      {edges.map((edge) => {
        const on = highlight?.edges.has(keyOf(edge));
        return (
          <g
            key={keyOf(edge)}
            className={`dfa-item dfa-arrow${mark(on)}`}
            tabIndex={0}
            role="img"
            aria-label={`Arrow from ${edge.src} to ${edge.dest} on ${edge.symbols.join(", ")}`}
            {...tracing({ src: edge.src, dest: edge.dest })}
          >
            {/* A wide invisible line, so a thin arrow is easy to point at */}
            <path d={edge.d} fill="none" stroke="transparent" strokeWidth="14" />
            <path className="dfa-edge" d={edge.d} fill="none" stroke="#334155" strokeWidth="2" markerEnd={`url(#${prefix}arrow${on ? "-on" : ""})`} />
          </g>
        );
      })}

      {/* Labels last, each centred on its own arrow, so nothing covers a symbol */}
      {edges.map((edge) => {
        const { label } = edge;
        return (
          <g key={keyOf(edge)} className={`dfa-item dfa-label${mark(highlight?.edges.has(keyOf(edge)))}`} {...tracing({ src: edge.src, dest: edge.dest })}>
            <rect x={label.x - label.w / 2} y={label.y - label.h / 2} width={label.w} height={label.h} rx="6" fill="white" stroke="#475569" strokeWidth="1.5" />
            <text textAnchor="middle" fontSize="15" fontWeight="800" fill="#0f172a">
              {label.lines.map((line, i) => (
                <tspan key={i} x={label.x} y={label.y + 5 + (i - (label.lines.length - 1) / 2) * 18}>{line}</tspan>
              ))}
            </text>
          </g>
        );
      })}
    </g>
  );
}
