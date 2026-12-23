// Runs inside the page, like findCutOff. Reads the machine back off the screen:
// which states an arrow joins comes from where its two ends are, and which arrow
// a label belongs to from which one it sits on. Nothing is taken from the
// accessible names, which the app writes from the same data it draws.
export function readDrawing() {
  const svg = document.querySelector("svg.dfa-svg");
  const centre = (box) => ({ x: box.left + box.width / 2, y: box.top + box.height / 2 });
  const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  const onScreen = (element, at) => new DOMPoint(at.x, at.y).matrixTransform(element.getScreenCTM());
  const pixelsPerUnit = svg.getScreenCTM().a;
  const painted = (element, property) => {
    const style = getComputedStyle(element);
    return style[property] !== "none" && style[property] !== "rgba(0, 0, 0, 0)"
      && style.visibility !== "hidden" && style.display !== "none" && Number(style.opacity) > 0;
  };

  // A head is drawn if the line's end marker exists, is filled and points along the line.
  const hasHead = (line) => {
    const style = getComputedStyle(line);
    const id = style.markerEnd.match(/#([^"')]+)/)?.[1];
    const marker = id && document.getElementById(id);
    const shape = marker?.querySelector("path");
    if (!shape || style.markerStart !== "none") return false;
    return marker.getAttribute("orient") === "auto" && shape.getBBox().width > 0 && painted(shape, "fill");
  };

  const states = [...svg.querySelectorAll("g.dfa-state")].map((group) => {
    const circles = [...group.querySelectorAll("circle")].filter((c) => painted(c, "stroke")).map((c) => {
      const box = c.getBoundingClientRect();
      return { ...centre(box), r: box.width / 2 };
    });
    return { name: group.querySelector("text").textContent, ...circles[0], circles };
  });
  // The state whose outline a point lies on, or null if it lies on none.
  const stateAt = (point) => states.find((s) => Math.abs(distance(point, s) - s.r) <= 3 * pixelsPerUnit + 1)?.name ?? null;

  const arrows = [...svg.querySelectorAll("g.dfa-arrow path.dfa-edge")].map((path) => {
    const length = path.getTotalLength();
    const steps = Math.max(32, Math.ceil(length / 3));
    const points = Array.from({ length: steps + 1 }, (_, i) =>
      onScreen(path, path.getPointAtLength((length * i) / steps)));
    return { points, from: stateAt(points[0]), to: stateAt(points.at(-1)), head: hasHead(path) && painted(path, "stroke"), symbols: [] };
  });

  const strayLabels = [];
  for (const label of svg.querySelectorAll("g.dfa-label")) {
    const at = centre(label.querySelector("rect").getBoundingClientRect());
    const text = [...label.querySelectorAll("tspan")].map((line) => line.textContent).join(" ");
    let nearest, gap = Infinity;
    for (const arrow of arrows) {
      const d = Math.min(...arrow.points.map((p) => distance(p, at)));
      if (d < gap) [nearest, gap] = [arrow, d];
    }
    if (gap <= 8 * pixelsPerUnit) nearest.symbols.push(...text.split(/[,\s]+/).filter(Boolean));
    else strayLabels.push(text);
  }

  const line = svg.querySelector("g.dfa-item > line");
  const start = line && {
    to: stateAt(onScreen(line, { x: line.x2.baseVal.value, y: line.y2.baseVal.value })),
    head: hasHead(line) && painted(line, "stroke"),
  };

  return {
    states: states.map((s) => ({
      name: s.name,
      circles: s.circles.length,
      // every extra ring sits inside the outline, around the same point
      nested: s.circles.slice(1).every((c) => c.r < s.r && distance(c, s) <= 1),
    })),
    arrows: arrows.map(({ from, to, head, symbols }) => ({ from, to, head, symbols })),
    strayLabels,
    start,
  };
}
