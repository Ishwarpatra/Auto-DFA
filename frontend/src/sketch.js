// Hand-drawn strokes: the same seed always gives the same wobble.
export function rand(seed) {
  let h = 2166136261;
  for (const c of seed) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;
  return () => (h = (Math.imul(h, 1664525) + 1013904223) >>> 0) / 4294967296;
}

// A circle of radius r about 0,0, drawn once round and a little past its start.
export function sketchCircle(r, seed) {
  const n = rand(seed);
  const from = n() * 6.28;
  const turn = 6.28 + 0.35 + n() * 0.3;
  const steps = 9;
  const at = (a, k) => `${(Math.cos(a) * k).toFixed(1)} ${(Math.sin(a) * k).toFixed(1)}`;
  let d = `M ${at(from, r + n() * 2 - 1)}`;
  for (let i = 1; i <= steps; i++) {
    const a = from + (turn * i) / steps;
    const mid = a - turn / steps / 2;
    d += ` Q ${at(mid, (r + n() * 3 - 1.5) / Math.cos(turn / steps / 2))} ${at(a, r + n() * 2.4 - 1.2)}`;
  }
  return d;
}
