// Checks on the static files: colour contrast (WCAG AA) and third-party requests.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const css = read("./index.css");
const appCss = read("./App.css") + read("./pages/pages.css");
const colour = (name) => css.match(new RegExp(`--${name}:\\s*(#[0-9a-f]{6})`, "i"))[1];

const luminance = (hex) =>
  [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
    .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
const contrast = (a, b) => {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
};

test("E01 the green 'Valid: Yes' is readable on the panel", () => {
  const ratio = contrast(colour("accent-success"), colour("bg-secondary"));
  assert.ok(ratio >= 4.5, ratio.toFixed(2));
});

test("E05 muted text is readable on every background it is used on", () => {
  for (const background of [colour("bg-secondary"), colour("bg-sidebar"), colour("bg-primary")]) {
    const ratio = contrast(colour("text-muted"), background);
    assert.ok(ratio >= 4.5, `${ratio.toFixed(2)} on ${background}`);
  }
});

test("E05 the muted hint is not faded further with opacity", () => {
  assert.doesNotMatch(appCss.match(/\.canvas-empty-hint\s*{[^}]*}/)[0], /opacity/);
});

test("text and control edges are readable on the dark panels", () => {
  for (const background of [colour("bg-secondary"), colour("bg-sidebar"), colour("bg-primary")]) {
    for (const name of ["text-primary", "text-secondary", "text-muted", "accent-text"]) {
      const ratio = contrast(colour(name), background);
      assert.ok(ratio >= 4.5, `${name} ${ratio.toFixed(2)} on ${background}`);
    }
    // the edge of a button or a field
    const edge = contrast(colour("border-strong"), background);
    assert.ok(edge >= 3, `border-strong ${edge.toFixed(2)} on ${background}`);
  }
});

test("B08 the page loads nothing from other sites", () => {
  const sources = read("../index.html") + css + appCss;
  assert.deepEqual(sources.match(/(?:href|src)="(?:https?:)?\/\/[^"]*"|url\(\s*["']?(?:https?:)?\/\/[^)]*\)|@import[^;]*/g), null);
});
