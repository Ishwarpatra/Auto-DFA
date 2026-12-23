// The script behind `npm test` and `npm run test:browser` must not pass when it
// has nothing to run.
import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("../test-support/runTests.js", import.meta.url));

// Without this variable the inner `node --test` runs as it would from a shell.
const env = { ...process.env };
delete env.NODE_TEST_CONTEXT;
const run = (cwd) => spawnSync(process.execPath, [script, "tests", ".test.js"], { cwd, env, encoding: "utf8" });

test("fails with no test files, and otherwise passes on the tests' own result", (t) => {
  const root = mkdtempSync(join(tmpdir(), "autodfa-run-"));
  t.after(() => rmSync(root, { recursive: true, force: true }));

  assert.equal(run(root).status, 1, "a missing folder");
  writeFileSync(join(root, "not-a-test.js"), "");
  const nothing = run(root);
  assert.equal(nothing.status, 1, "no matching file");
  assert.match(nothing.stderr, /No test files/);

  const write = (body) => {
    rmSync(join(root, "tests"), { recursive: true, force: true });
    mkdirSync(join(root, "tests"));
    writeFileSync(join(root, "tests", "a.test.js"), body);
  };
  write('require("node:test")("passes", () => {});');
  assert.equal(run(root).status, 0, "a passing test");
  write('require("node:test")("fails", () => { throw new Error("no"); });');
  assert.equal(run(root).status, 1, "a failing test");
});
