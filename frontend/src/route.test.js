import { test } from "node:test";
import assert from "node:assert/strict";
import { generatorLink, parseRoute } from "./route.js";

test("an address chooses its screen", () => {
  for (const hash of ["", "#", "#/", "#main", "#/nothing"]) assert.equal(parseRoute(hash).page, "home", hash);
  assert.equal(parseRoute("#/app").page, "app");
  assert.equal(parseRoute("#/map").page, "map");
  assert.equal(parseRoute("#/draw").page, "draw");
});

test("a sentence survives the trip through the address", () => {
  for (const prompt of ["ends with 'a'", "starts with a & ends with b", "100% odd? #1"]) {
    assert.deepEqual(parseRoute(generatorLink(prompt)), { page: "app", prompt });
  }
  assert.equal(generatorLink(), "#/app");
});
