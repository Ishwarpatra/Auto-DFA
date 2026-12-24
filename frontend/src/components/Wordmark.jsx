// The product name in pixel letters, drawn from the small grid below.
const GLYPHS = {
  A: ".###.|#...#|#...#|#####|#...#|#...#|#...#",
  U: "#...#|#...#|#...#|#...#|#...#|#...#|.###.",
  T: "#####|..#..|..#..|..#..|..#..|..#..|..#..",
  O: ".###.|#...#|#...#|#...#|#...#|#...#|.###.",
  "-": "...|...|...|###|...|...|...",
  D: "####.|#...#|#...#|#...#|#...#|#...#|####.",
  F: "#####|#....|#....|####.|#....|#....|#....",
};

let at = 0;
const PIXELS = [..."AUTO-DFA"].map((letter) => {
  const rows = GLYPHS[letter].split("|");
  const left = at;
  at += rows[0].length + 1;
  return rows.flatMap((row, y) => [...row].map((dot, x) => (dot === "#" ? `M${left + x} ${y}h1v1h-1z` : ""))).join("");
}).join("");

export default function Wordmark() {
  return (
    <svg className="wordmark" viewBox={`-1 -1 ${at + 1} 9`} role="img" aria-label="Auto-DFA" shapeRendering="crispEdges">
      <path d={PIXELS} transform="translate(-0.5 0.5)" fill="#4de3ff" />
      <path d={PIXELS} transform="translate(0.5 -0.3)" fill="#ff5d8f" />
      <path d={PIXELS} fill="#f2f7ff" />
    </svg>
  );
}
