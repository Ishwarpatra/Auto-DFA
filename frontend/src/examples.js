// Sentences the app reads, grouped by kind. Every one is checked against the
// backend's parser by backend/src/tests/test_frontend_examples.py.
export const EXAMPLE_GROUPS = [
  { kind: "Patterns", prompts: ["ends with 'a'", "contains '01'", "starts with 'ab'", "starts with a and ends with b",
    "do not contain 00 or 11"] },
  { kind: "Counting", prompts: ["even number of 1s", "exactly two 0s", "length is divisible by 3"] },
  { kind: "Numbers", prompts: ["divisible by 3", "binary numbers divisible by 5"] },
  { kind: "Places", prompts: ["third symbol from the end is 1", "second symbol is 0",
    "strings over a,b that contain ab with at least 1 symbol before it and at most 1 symbol after it"] },
  { kind: "Order", prompts: ["a's followed by b's", "every b has an a just before it",
    "binary strings where 0 and 1 alternate"] },
  { kind: "Two counts", prompts: ["number of a plus number of b is divisible by 3",
    "the number of a times the number of b is even"] },
  { kind: "Exceptions", prompts: ["all binary strings except 11 and 111", "no strings over a,b are accepted"] },
];

// Sentences it refuses, with the reason it gives, word for word.
export const REFUSED = [
  { sentence: "strings with more 1s than 0s", reason: "Comparing how often two symbols occur is not a regular language, so no DFA exists for it." },
  { sentence: "does not start with 101 or 010", reason: "It is not clear how far the \"not\" reaches. Please repeat it for each condition." },
];
