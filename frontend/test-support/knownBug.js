// A test for a bug that is not fixed yet. node:test has no strict expected
// failure (a `todo` test stays quiet when it starts passing), so this is one:
// it passes while the body fails an assertion, and fails once the body passes.
// Any other error, such as a crash or a timeout, is a failure as usual.
import { test } from "node:test";
import assert from "node:assert/strict";

export function knownBug(name, reason, body) {
  test(`KNOWN BUG (${reason}): ${name}`, async (t) => {
    try {
      await body(t);
    } catch (error) {
      if (error instanceof assert.AssertionError) return;
      throw error;
    }
    assert.fail(`This passes now. If it is fixed, make it an ordinary test: ${reason}`);
  });
}
