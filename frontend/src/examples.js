// Sentences the app reads, grouped by kind. Every one is checked against the
// backend's parser by backend/src/tests/test_frontend_examples.py.
export const EXAMPLE_GROUPS = [
  { kind: "Patterns", prompts: ["ends with 'a'", "contains '01'", "starts with 'ab'", "starts with a and ends with b"] },
  { kind: "Counting", prompts: ["even number of 1s", "exactly two 0s", "length is divisible by 3"] },
  { kind: "Numbers", prompts: ["divisible by 3", "binary numbers divisible by 5"] },
  { kind: "Places", prompts: ["third symbol from the end is 1", "second symbol is 0"] },
];

// Sentences it refuses, with the reason it gives, word for word.
export const REFUSED = [
  { sentence: "strings with more 1s than 0s", reason: "Comparing how often two symbols occur is not a regular language, so no DFA exists for it." },
  { sentence: "does not start with 101 or 010", reason: "It is not clear how far the \"not\" reaches. Please repeat it for each condition." },
];
