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
  start: { fill: "#0e3150", stroke: "#4de3ff", text: "#e8f1ff" },
  accept: { fill: "#3a1638", stroke: "#ff5d8f", text: "#ffffff" },
  regular: { fill: "#152747", stroke: "#8ea3c9", text: "#e8f1ff" },
  dead: { fill: "#2a1622", stroke: "#c2687c", text: "#ffd5de" },
  arrow: "#a9bfe6",
  arrowOn: "#ffd166",
  edge: "#a9bfe6",
  startText: "#b7c6e3",
  label: { fill: "#0b1530", stroke: "#6d88b8", text: "#f2f7ff" },
};
