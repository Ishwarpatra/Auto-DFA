// Draws the self-made test pictures in cases/ and writes their answer files.
// The pictures are committed; run this only to change them, then look at each one.
//
//   cd frontend && npm ci && node ../backend/qa/diagram_eval/draw_cases.mjs
//
// Uses the frontend's own packages and a Chrome or Edge already on the machine.
// "app" pictures are screenshots of the web page; "textbook" and "refuse" ones
// are drawn here. Nothing is hand drawn or photographed.
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const frontend = fileURLToPath(new URL("../../../frontend/", import.meta.url));
const cases = fileURLToPath(new URL("./cases/", import.meta.url));
const load = (path) => import(pathToFileURL(join(frontend, "node_modules", path)).href);
const { chromium } = await load("playwright-core/index.mjs");
const { build, preview } = await load("vite/dist/node/index.js");

const R = 28;
const rad = (degrees) => (degrees * Math.PI) / 180;
const at = ([x, y], angle, distance) => [x + Math.cos(angle) * distance, y + Math.sin(angle) * distance];
const toward = (from, to, distance) => at(from, Math.atan2(to[1] - from[1], to[0] - from[0]), distance);
const xy = (point) => point.map((v) => v.toFixed(1)).join(" ");
const text = ([x, y], value, size = 20) =>
  `<text x="${x}" y="${y}" font-size="${size}" text-anchor="middle" dominant-baseline="middle">${value}</text>`;
const stroke = (d, head = true) =>
  `<path d="${d}" fill="none" stroke="black" stroke-width="1.6"${head ? ' marker-end="url(#head)"' : ""}/>`;
const svg = (width, height, body) =>
  `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"
    style="background:white;font-family:'Times New Roman',serif;font-style:italic">
    <defs><marker id="head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="9" markerHeight="9" orient="auto">
    <path d="M0 0 L10 5 L0 10 z"/></marker></defs>${body}</svg>`;

// An edge is [from, to, label, how]: how is a bend in pixels, or the angle of a self-loop.
function arrow(places, [from, to, label, how = 0]) {
  const a = places[from];
  const b = places[to];
  if (from === to) {
    const angle = rad(how);
    const d = `M${xy(at(a, angle - rad(22), R))} C${xy(at(a, angle - rad(30), R * 3.1))} ` +
      `${xy(at(a, angle + rad(30), R * 3.1))} ${xy(at(a, angle + rad(22), R))}`;
    return stroke(d) + text(at(a, angle, R * 2.6 + 12), label);
  }
  const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const normal = [(b[1] - a[1]) / length, -(b[0] - a[0]) / length]; // left of the direction of travel
  const middle = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const control = [middle[0] + normal[0] * how * 2, middle[1] + normal[1] * how * 2];
  const side = how < 0 ? -1 : 1;
  const out = how + side * 23; // clear of the curve, whose ends lean the same way
  const place = [middle[0] + normal[0] * out, middle[1] + normal[1] * out];
  return stroke(`M${xy(toward(a, control, R))} Q${xy(control)} ${xy(toward(b, control, R))}`) + text(place, label);
}

function machine({ width, height, places, accept, start, edges }) {
  let body = "";
  for (const [name, place] of Object.entries(places)) {
    const [x, y] = place;
    body += `<circle cx="${x}" cy="${y}" r="${R}" fill="none" stroke="black" stroke-width="1.6"/>`;
    if (accept.includes(name)) body += `<circle cx="${x}" cy="${y}" r="${R - 5}" fill="none" stroke="black" stroke-width="1.6"/>`;
    body += text(place, name);
  }
  if (start) body += stroke(`M${xy([places[start][0] - R - 45, places[start][1]])} L${xy([places[start][0] - R, places[start][1]])}`);
  return svg(width, height, body + edges.map((edge) => arrow(places, edge)).join(""));
}

function truth({ places, accept, start, edges }) {
  const transitions = Object.fromEntries(Object.keys(places).map((name) => [name, {}]));
  const alphabet = new Set();
  for (const [from, to, label] of edges) {
    for (const symbol of label.split(",").map((s) => s.trim())) {
      transitions[from][symbol] = to;
      alphabet.add(symbol);
    }
  }
  return { states: Object.keys(places), alphabet: [...alphabet].sort(), start_state: start, accept_states: accept, transitions };
}

const TEXTBOOK = {
  "ends-with-ab": {
    width: 640, height: 320, start: "q0", accept: ["q2"],
    places: { q0: [130, 160], q1: [320, 160], q2: [510, 160] },
    edges: [["q0", "q0", "b", -90], ["q0", "q1", "a"], ["q1", "q1", "a", -90], ["q1", "q2", "b", 25],
      ["q2", "q1", "a", 25], ["q2", "q0", "b", 110]],
  },
  "even-length": {
    width: 520, height: 260, start: "A", accept: ["A"],
    places: { A: [140, 130], B: [380, 130] },
    edges: [["A", "B", "0,1", 45], ["B", "A", "0,1", 45]],
  },
  "only-ab": { // no trap state: several arrows are missing
    width: 560, height: 220, start: "s0", accept: ["s2"],
    places: { s0: [120, 110], s1: [290, 110], s2: [460, 110] },
    edges: [["s0", "s1", "a"], ["s1", "s2", "b"]],
  },
  "even-0s-even-1s": {
    width: 520, height: 480, start: "p", accept: ["p"],
    places: { p: [150, 130], q: [380, 130], r: [150, 350], s: [380, 350] },
    edges: [["p", "q", "0", 25], ["q", "p", "0", 25], ["r", "s", "0", 25], ["s", "r", "0", 25],
      ["p", "r", "1", 25], ["r", "p", "1", 25], ["q", "s", "1", 25], ["s", "q", "1", 25]],
  },
  "starts-with-1": {
    width: 520, height: 400, start: "A", accept: ["B"],
    places: { A: [130, 130], B: [380, 130], C: [255, 290] },
    edges: [["A", "B", "1"], ["A", "C", "0"], ["B", "B", "0,1", -90], ["C", "C", "0,1", 90]],
  },
  "as-mod-3": {
    width: 540, height: 440, start: "0", accept: ["0"],
    places: { 0: [140, 150], 1: [400, 150], 2: [270, 340] },
    edges: [["0", "0", "b", -90], ["1", "1", "b", -90], ["2", "2", "b", 90], ["0", "1", "a"], ["1", "2", "a"],
      ["2", "0", "a"]],
  },
};

const PAIR = { width: 520, height: 280, start: "q0", accept: ["q1"], places: { q0: [140, 150], q1: [380, 150] } };
const flowBox = (y, label) =>
  `<rect x="140" y="${y}" width="200" height="50" fill="none" stroke="black" stroke-width="1.6"/>${text([240, y + 25], label)}`;
const REFUSE = {
  "nfa-two-arrows": [
    "two arrows for 'a' leave q0",
    machine({ ...PAIR, edges: [["q0", "q0", "a,b", -90], ["q0", "q1", "a"]] }),
  ],
  "epsilon-arrow": [
    "an epsilon arrow",
    machine({ ...PAIR, edges: [["q0", "q1", "ε", 40], ["q1", "q0", "b", 40], ["q1", "q1", "a", -90]] }),
  ],
  "no-start-arrow": [
    "no start arrow is drawn",
    machine({ ...PAIR, start: null, edges: [["q0", "q1", "1", 40], ["q1", "q0", "1", 40], ["q0", "q0", "0", -90],
      ["q1", "q1", "0", -90]] }),
  ],
  "flowchart": [
    "a flowchart, not an automaton",
    svg(480, 360, flowBox(30, "Read a number") + flowBox(150, "Double it") + flowBox(270, "Print it") +
      stroke("M240 80 L240 150") + stroke("M240 200 L240 270")),
  ],
};

// Prompts answered in frontend/e2e/fixtures.json.
const APP = {
  "app-contains-01": "contains '01'",
  "app-even-1s": "even number of 1s",
  "app-starts-ab": "starts with 'ab'",
  "app-divisible-5": "divisible by 5",
  "app-divisible-7": "divisible by 7",
  "app-all-strings": "all strings over {0,1}",
};

let count = 0;
function save(name, picture, answer) {
  writeFileSync(join(cases, `${name}.png`), picture);
  // Half to change the prompt with, half to quote figures from.
  const set = count++ % 2 ? "score" : "tune";
  const { kind, ...rest } = answer;
  writeFileSync(join(cases, `${name}.json`), `${JSON.stringify({ kind, set, ...rest }, null, 1)}\n`);
}

mkdirSync(cases, { recursive: true });
const outDir = mkdtempSync(join(tmpdir(), "autodfa-cases-"));
let server;
let browser;
try {
  await build({ root: frontend, logLevel: "error", build: { outDir, emptyOutDir: true } });
  server = await preview({
    root: frontend, logLevel: "error", build: { outDir }, preview: { port: 5241, strictPort: true, host: "127.0.0.1" },
  });
  browser = await chromium.launch({ channel: "chrome" }).catch(() => chromium.launch({ channel: "msedge" }));
  const page = await browser.newPage({ viewport: { width: 1280, height: 800 } });
  const url = "http://127.0.0.1:5241/";
  const fixtures = JSON.parse(readFileSync(join(frontend, "e2e/fixtures.json"), "utf8"));
  await page.route("**/*", (route) => (route.request().url().startsWith(url) ? route.continue() : route.abort()));
  await page.route("**/generate", (route) => route.fulfill({ json: fixtures[route.request().postDataJSON().prompt] }));

  for (const [name, prompt] of Object.entries(APP)) {
    await page.goto(url);
    await page.fill("#dfa-prompt", prompt);
    await page.click(".generate-btn");
    await page.waitForSelector("svg.dfa-svg g.dfa-state");
    // The panel beside the drawing spells out the answer, so it must not be in the picture.
    await page.addStyleTag({ content: ".dfa-info, .zoom-controls { visibility: hidden !important; }" });
    await page.waitForTimeout(500);
    const box = await page.locator("svg.dfa-svg > g").boundingBox();
    const clip = { x: box.x - 16, y: box.y - 16, width: box.width + 32, height: box.height + 32 };
    const { states, alphabet, start_state, accept_states, transitions } = fixtures[prompt].dfa;
    save(name, await page.screenshot({ clip }),
      { kind: "app", dfa: { states, alphabet, start_state, accept_states, transitions } });
  }

  const draw = async (markup) => {
    await page.setContent(`<body style="margin:0">${markup}</body>`);
    return page.locator("svg").screenshot();
  };
  for (const [name, spec] of Object.entries(TEXTBOOK)) {
    save(name, await draw(machine(spec)), { kind: "textbook", dfa: truth(spec) });
  }
  for (const [name, [why, markup]] of Object.entries(REFUSE)) {
    save(name, await draw(markup), { kind: "refuse", expect: "refused", why });
  }
  console.log(`${count} pictures written to ${cases}`);
} finally {
  await browser?.close();
  await server?.close();
  rmSync(outDir, { recursive: true, force: true });
}
