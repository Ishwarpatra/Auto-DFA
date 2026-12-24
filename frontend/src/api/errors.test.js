import { test } from "node:test";
import assert from "node:assert/strict";
import { errorMessage, requestError } from "./errors.js";

const detail = (error, error_type, hint) => ({ detail: { error, error_type, hint } });

test("400 and other {error, hint} details show the reason and the hint once punctuated", () => {
  const text = errorMessage(detail("Prompt not understood.", "ValidationError", "Try: ends with a"), 400);
  assert.equal(text, "Invalid request: Prompt not understood. Hint: Try: ends with a");
  assert.match(errorMessage(detail("Too large", "PayloadTooLarge", "Shorten it."), 413), /Too large.*Shorten it\./);
});

test("422 shows the validation reason from FastAPI's list", () => {
  const body = { detail: [{ type: "value_error", loc: ["body", "prompt"], msg: "Value error, Prompt exceeds maximum length of 500 characters.", input: "aaaa" }] };
  assert.equal(errorMessage(body, 422), "Invalid request: Prompt exceeds maximum length of 500 characters.");
});

test("429 from slowapi has no detail but still gives its reason", () => {
  assert.equal(
    errorMessage({ error: "Rate limit exceeded: 10 per 1 minute" }, 429),
    "Rate limit exceeded: 10 per 1 minute. Wait a moment, then try again.",
  );
});

test("503 says when to try again if Retry-After is readable", () => {
  const body = detail("The server is busy.", "ServiceUnavailable", "");
  assert.equal(errorMessage(body, 503, "7"), "Service unavailable: The server is busy. Try again in 7 seconds.");
  assert.equal(errorMessage(body, 503, "Wed, 21 Oct 2026 07:28:00 GMT"), "Service unavailable: The server is busy.");
});

test("responses with no usable body still say what happened", () => {
  assert.match(errorMessage({}, 413), /too large/i);
  assert.match(errorMessage({}, 422), /could not accept/);
  assert.match(errorMessage({}, 429), /Too many requests/);
  assert.match(errorMessage({}, 503), /busy/);
  assert.match(errorMessage({}, 504), /took too long/);
  assert.match(errorMessage({}, 418), /418/);
  assert.match(errorMessage(null, 500), /Internal server error/);
});

test("a plain string detail is shown as it is", () => {
  assert.equal(errorMessage({ detail: "Not Found" }, 404), "Not Found");
});

test("when no answer comes, the address is named only if there is one of its own", () => {
  const none = new TypeError("Failed to fetch");
  assert.equal(requestError(none, ""), "Cannot connect to the API. Ensure the backend is running.");
  assert.match(requestError(none, "http://localhost:8000"), /API at http:\/\/localhost:8000\./);
  assert.equal(requestError(new Error("Too many requests."), ""), "Too many requests.");
});
