// Runs inside the page (Playwright sends the function's source to the browser, so
// it must not use anything from outside itself). Returns what is wrong with the
// result on screen: one sentence for each thing that is cut off, covered or
// spilling out of its box. An empty list means everything can be seen.
export function findCutOff() {
  const problems = [];
  const SLACK = 1; // pixels, for rounding
  const say = (text) => { if (!problems.includes(text)) problems.push(text); };

  const frame = document.querySelector(".canvas-frame");
  const svg = document.querySelector("svg.dfa-svg");
  const notice = document.querySelector(".canvas-notice");
  const panel = document.querySelector(".dfa-info");
  const drawing = svg ?? notice;
  if (!drawing) return ["nothing is on screen"];

  // The part of the screen an element's content can be seen in: every ancestor
  // that hides its overflow cuts it down. html and body clip to the window.
  const visibleArea = (element) => {
    const area = { left: -Infinity, top: -Infinity, right: Infinity, bottom: Infinity };
    const cut = (box, x, y) => {
      if (x) { area.left = Math.max(area.left, box.left); area.right = Math.min(area.right, box.right); }
      if (y) { area.top = Math.max(area.top, box.top); area.bottom = Math.min(area.bottom, box.bottom); }
    };
    const hides = (value) => value === "hidden" || value === "clip";
    const windowBox = { left: 0, top: 0, right: window.innerWidth, bottom: window.innerHeight };
    for (let el = element; el && el !== document.documentElement; el = el.parentElement) {
      const style = getComputedStyle(el);
      cut(el === document.body ? windowBox : el.getBoundingClientRect(), hides(style.overflowX), hides(style.overflowY));
    }
    cut(windowBox, true, false); // nothing should need sideways scrolling
    return area;
  };
  const inside = (r, area) => r.left >= area.left - SLACK && r.top >= area.top - SLACK
    && r.right <= area.right + SLACK && r.bottom <= area.bottom + SLACK;
  const meet = (a, b) => a.left < b.right - SLACK && a.right > b.left + SLACK
    && a.top < b.bottom - SLACK && a.bottom > b.top + SLACK;

  const overlays = [[panel, "the properties panel"], [document.querySelector(".zoom-controls"), "the zoom buttons"]]
    .filter(([element]) => element);
  const check = (box, what, area) => {
    if (!inside(box, area)) say(`${what} is cut off`);
    for (const [element, name] of overlays) {
      if (meet(box, element.getBoundingClientRect())) say(`${what} is under ${name}`);
    }
  };

  // The frame and the panel themselves must be on screen.
  const page = visibleArea(frame.parentElement);
  if (!inside(frame.getBoundingClientRect(), page)) say("the canvas frame is cut off");
  if (panel && !inside(panel.getBoundingClientRect(), visibleArea(panel.parentElement))) say("the properties panel is cut off");

  if (notice) {
    // A long message may scroll inside its box, so the box must be on screen and
    // whatever part of the text is showing must not be covered.
    const box = notice.getBoundingClientRect();
    const area = visibleArea(notice.parentElement);
    if (!inside(box, area)) say("the message box is cut off");
    if (notice.scrollWidth > notice.clientWidth + SLACK) say("the message runs out of its box sideways");
    const text = document.createTreeWalker(notice, NodeFilter.SHOW_TEXT);
    while (text.nextNode()) {
      const range = document.createRange();
      range.selectNodeContents(text.currentNode);
      for (const r of range.getClientRects()) {
        const shown = {
          left: Math.max(r.left, box.left), top: Math.max(r.top, box.top),
          right: Math.min(r.right, box.right), bottom: Math.min(r.bottom, box.bottom),
        };
        if (shown.left < shown.right && shown.top < shown.bottom) {
          check(shown, `the message "${text.currentNode.textContent.slice(0, 30)}"`, area);
        }
      }
    }
    return problems;
  }

  const area = visibleArea(svg);
  const pointsAlong = (path) => {
    const toScreen = path.getScreenCTM();
    const length = path.getTotalLength();
    const steps = Math.max(1, Math.ceil(length / 4));
    return Array.from({ length: steps + 1 }, (_, i) => {
      const p = path.getPointAtLength((length * i) / steps).matrixTransform(toScreen);
      return { left: p.x, right: p.x, top: p.y, bottom: p.y };
    });
  };

  for (const state of svg.querySelectorAll("g.dfa-state")) {
    const name = state.querySelector("text").textContent;
    const circle = state.querySelector("circle").getBoundingClientRect();
    const text = state.querySelector("text").getBoundingClientRect();
    if (!circle.width) say(`state ${name} has no size`);
    check(circle, `state ${name}`, area);
    if (text.left < circle.left - SLACK || text.right > circle.right + SLACK) say(`the name ${name} spills out of its state`);
  }
  for (const label of svg.querySelectorAll("g.dfa-label")) {
    const symbols = label.querySelector("text").textContent;
    const box = label.querySelector("rect").getBoundingClientRect();
    if (!box.width) say(`the label "${symbols}" has no size`);
    check(box, `the label "${symbols}"`, area);
    for (const line of label.querySelectorAll("tspan")) {
      const r = line.getBoundingClientRect();
      if (r.left < box.left - SLACK || r.right > box.right + SLACK) say(`the text of label "${symbols}" spills out of its box`);
    }
  }
  for (const arrow of svg.querySelectorAll("g.dfa-arrow")) {
    for (const point of pointsAlong(arrow.querySelector("path.dfa-edge"))) check(point, arrow.getAttribute("aria-label"), area);
  }
  const start = svg.querySelector("g.dfa-item > line");
  if (!start) say("the start arrow is missing");
  else {
    check(start.getBoundingClientRect(), "the start arrow", area);
    check(start.parentElement.querySelector("text").getBoundingClientRect(), "the START text", area);
  }
  return problems;
}
