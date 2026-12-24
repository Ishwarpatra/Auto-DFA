// Colours of a drawing. They are written into the SVG itself, so that a downloaded
// picture needs no stylesheet: PRINT is for files on white, SCREEN for the app.
export const PRINT = {
  start: { fill: "#7ec8e3", stroke: "#4a90d9", text: "#1a365d" },
  accept: { fill: "#c4b5fd", stroke: "#8b5cf6", text: "#4c1d95" },
  regular: { fill: "#e2e8f0", stroke: "#94a3b8", text: "#334155" },
  dead: { fill: "#fecaca", stroke: "#ef4444", text: "#991b1b" },
  arrow: "#1e293b",
  arrowOn: "#1d4ed8",
  edge: "#334155",
  startText: "#475569",
  label: { fill: "white", stroke: "#475569", text: "#0f172a" },
};

export const SCREEN = {
  // the screen's drawing has a second pencil line and is lettered by hand
  sketch: true,
  font: "'Patrick Hand', 'Segoe Print', 'Comic Sans MS', cursive",
  start: { fill: "#fffdf7", stroke: "#1f5fbf", text: "#2b2b2e" },
  accept: { fill: "#fffdf7", stroke: "#2b2b2e", text: "#2b2b2e" },
  regular: { fill: "#fffdf7", stroke: "#2b2b2e", text: "#2b2b2e" },
  dead: { fill: "#fdecea", stroke: "#a5322a", text: "#7a231d" },
  arrow: "#2b2b2e",
  arrowOn: "#1f5fbf",
  edge: "#2b2b2e",
  startText: "#1c559f",
  label: { fill: "#fffdf7", stroke: "#c9c3b0", text: "#2b2b2e" },
};
