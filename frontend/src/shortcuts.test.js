import { test } from "node:test";
import assert from "node:assert/strict";
import { isSubmitShortcut } from "./shortcuts.js";

const enter = (keys) => ({ key: "Enter", ctrlKey: false, metaKey: false, ...keys });

test("E06 Ctrl+Enter and Cmd+Enter submit", () => {
  assert.equal(isSubmitShortcut(enter({ ctrlKey: true }), false), true);
  assert.equal(isSubmitShortcut(enter({ metaKey: true }), false), true);
});

test("E06 nothing is submitted while a request is running", () => {
  assert.equal(isSubmitShortcut(enter({ ctrlKey: true }), true), false);
  assert.equal(isSubmitShortcut(enter({ metaKey: true }), true), false);
});

test("Enter alone and other keys do not submit", () => {
  assert.equal(isSubmitShortcut(enter({}), false), false);
  assert.equal(isSubmitShortcut({ key: "a", ctrlKey: true }, false), false);
});
