"""
Regressions found by the review of the correctness branch.

As in test_prompt_correctness.py, each expected language is a plain Python
predicate, compared with the DFA on all strings up to a length above its size.
"""
import csv
import itertools
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from core.agents import AnalystAgent, ArchitectAgent
from core.models import DFA, LogicSpec
from core.optimizer import cleanup_dfa
from core.validator import DeterministicValidator

QA_DIR = Path(__file__).resolve().parents[2] / "qa"

validator = DeterministicValidator()
analyst = AnalystAgent(model_name="test")


@pytest.fixture(scope="module")
def architect():
    """An architect that never reads or writes the on-disk cache."""
    with patch("diskcache.Cache") as cache_class:
        cache_class.return_value.get.return_value = None
        yield ArchitectAgent(model_name="test")


def words(alphabet, max_length):
    for length in range(max_length + 1):
        for letters in itertools.product(alphabet, repeat=length):
            yield "".join(letters)


def check(architect, prompt, alphabet, predicate, length=0):
    spec = analyst.analyze(prompt)
    dfa = architect.design(spec)
    assert sorted(dfa.alphabet) == sorted(alphabet)
    # keep the number of strings manageable for large alphabets
    longest = max(len(dfa.states) + 1, length)
    while len(dfa.alphabet) ** longest > 100_000:
        longest -= 1
    for word in words(sorted(dfa.alphabet), longest):
        assert dfa.accepts(word) == predicate(word), f"{prompt!r}: wrong answer on {word!r}"
    assert validator.validate(dfa, spec) == (True, "Passed")


def refused(prompt):
    with pytest.raises(ValueError) as error:
        analyst.analyze(prompt)
    assert 0 < len(str(error.value)) < 300


ones = lambda s: s.count("1")
zeros = lambda s: s.count("0")


def ends(*suffixes):
    return lambda s: s.endswith(suffixes)


def starts(*prefixes):
    return lambda s: s.startswith(prefixes)


def value_divisible(base, k):
    return lambda s: (int(s, base) if s else 0) % k == 0


def same_ends(s):
    return s != "" and s[0] == s[-1]


ANSWERED = [
    # B1: "or with X" repeats the earlier verb
    ("strings that end with 00 or with 11", "01", ends("00", "11"), 0),
    ("starting with ab or with ba", "ab", starts("ab", "ba"), 0),
    ("begin with 01 or with 10", "01", starts("01", "10"), 0),
    ("starts with 0 or ends with 1 or with 00", "01", lambda s: s.startswith("0") or s.endswith(("1", "00")), 0),
    ("strings with 00 or with 11", "01", lambda s: "00" in s or "11" in s, 0),
    # B2: the base of the strings wins; "decimal value" describes the number
    ("binary strings whose decimal value is divisible by 3", "01", value_divisible(2, 3), 0),
    ("binary strings representing a decimal number divisible by 4", "01", value_divisible(2, 4), 0),
    ("ternary strings whose decimal value is divisible by 4", "012", value_divisible(3, 4), 0),
    ("over {0,1}, decimal value divisible by 3", "01", value_divisible(2, 3), 0),
    ("decimal strings divisible by 4", "0123456789", value_divisible(10, 4), 0),
    # B3: comparing a count with a number is regular
    ("number of 1s is 2", "01", lambda s: ones(s) == 2, 6),
    ("the number of a's is 3", "ab", lambda s: s.count("a") == 3, 7),
    ("number of 0s equals 1", "01", lambda s: zeros(s) == 1, 0),
    # B4: every listed pattern belongs to both verbs
    ("strings that begin or end with 00 or 11", "01",
     lambda s: s.startswith(("00", "11")) or s.endswith(("00", "11")), 0),
    ("begin or end with 00 or with 11", "01",
     lambda s: s.startswith(("00", "11")) or s.endswith(("00", "11")), 0),
    # B5: =< and =>
    ("length =< 3", "01", lambda s: len(s) <= 3, 0),
    ("length => 3", "01", lambda s: len(s) >= 3, 0),
    ("number of 1s => 2", "01", lambda s: ones(s) >= 2, 0),
    ("length != 3", "01", lambda s: len(s) != 3, 0),
    # S2: clauses that are clearly outside an earlier "not"
    ("does not contain 00 and contains 11", "01", lambda s: "00" not in s and "11" in s, 0),
    ("without 11 and with 00", "01", lambda s: "11" not in s and "00" in s, 0),
    ("strings with no consecutive 1s and of even length", "01",
     lambda s: "11" not in s and len(s) % 2 == 0, 0),
    ("not divisible by 3 but divisible by 2", "01",
     lambda s: value_divisible(2, 2)(s) and not value_divisible(2, 3)(s), 0),
    # S4: classroom wordings
    ("even number of 0s and 1s", "01", lambda s: zeros(s) % 2 == 0 and ones(s) % 2 == 0, 0),
    ("odd number of 0s and 1s", "01", lambda s: zeros(s) % 2 == 1 and ones(s) % 2 == 1, 0),
    ("at least two a's and two b's", "ab", lambda s: s.count("a") >= 2 and s.count("b") >= 2, 0),
    ("exactly 2 ones and 3 zeros", "01", lambda s: ones(s) == 2 and zeros(s) == 3, 8),
    ("strings of 0s and 1s that end with 1", "01", ends("1"), 0),
    ("all strings of 0's and 1's ending in 00", "01", ends("00"), 0),
    ("strings of a's and b's with an even number of a's", "ab", lambda s: s.count("a") % 2 == 0, 0),
    ("all strings over {a,b}", "ab", lambda s: True, 0),
    ("accept all binary strings", "01", lambda s: True, 0),
    ("at least two consecutive 0s", "01", lambda s: "00" in s, 0),
    ("two or more consecutive 1s", "01", lambda s: "11" in s, 0),
    ("no two 1s in a row", "01", lambda s: "11" not in s, 0),
    ("contains three 0s in a row", "01", lambda s: "000" in s, 0),
    ("length 3 or more", "01", lambda s: len(s) >= 3, 0),
    ("length 3 or less", "01", lambda s: len(s) <= 3, 0),
    ("strings longer than 3", "01", lambda s: len(s) > 3, 0),
    ("strings that are no longer than 3", "01", lambda s: len(s) <= 3, 0),
    ("shorter than 4", "01", lambda s: len(s) < 4, 0),
    ("odd length strings", "01", lambda s: len(s) % 2 == 1, 0),
    ("length of the string is at least 4", "01", lambda s: len(s) >= 4, 0),
    ("the number of 1s in the string is even", "01", lambda s: ones(s) % 2 == 0, 0),
    ("contains 00 but not 11", "01", lambda s: "00" in s and "11" not in s, 0),
    ("starts with 1 but not 11", "01", lambda s: s.startswith("1") and not s.startswith("11"), 0),
    ("starts and ends with the same symbol", "01", same_ends, 0),
    ("over {a,b,c}, starts and ends with the same letter", "abc", same_ends, 0),
    ("ends with the same symbol it starts with", "01", same_ends, 0),
    ("strings containing both 00 and 11", "01", lambda s: "00" in s and "11" in s, 0),
    ("ending in either 01 or 10", "01", ends("01", "10"), 0),
    # M1: an apostrophe is not an opening quote
    ("the string's length is at least 3", "01", lambda s: len(s) >= 3, 0),
    ("number of zero's is even", "01", lambda s: zeros(s) % 2 == 0, 0),
]


@pytest.mark.parametrize("prompt,alphabet,predicate,length", ANSWERED, ids=[a[0] for a in ANSWERED])
def test_wording_gives_the_right_dfa(architect, prompt, alphabet, predicate, length):
    check(architect, prompt, alphabet, predicate, length)


REFUSED = [
    # B1
    "do not start with 1 or with 0", "strings of length 3 or with 5", "strings that end with 00 or has 11",
    "first symbol is 1 or with 0", "starts with 1 and with 00", "ends with 00 or with zeros",
    "ends with 00 or with the substring 11",
    # B2: no base stated for the strings
    "representing a decimal number divisible by 4", "decimal multiples of 5",
    "strings whose decimal value is divisible by 3", "decimal value divisible by 3",
    "binary strings representing a ternary number divisible by 3",
    # B3: these really are not regular
    "number of 1s equals number of 0s", "number of 0s equals 1s", "more 1s than 0s",
    # B5
    "length >> 3",
    # S2
    "strings without prefix 01 and suffix 10",
    "do not have an even number of 1s and an odd number of 0s",
    "not starting with 0 and ending with 1", "not divisible by 3 and divisible by 2",
    "does not contain 00 but not 11", "does not contain both 00 and 11",
    "does not end in either 01 or 10", "does not start and end with the same symbol",
    # S4: still ambiguous
    "even number of 0s or 1s", "at least 2 ones and zeros", "contains 00 and two 1s",
    "between 1 and 2 a's and 3 b's", "starts and ends with the same letter", "all strings",
    "at most two consecutive 0s", "contains both 00 or 11",
]


@pytest.mark.parametrize("prompt", REFUSED)
def test_ambiguous_wording_is_refused(prompt):
    refused(prompt)


# S5: bounds on one quantity share one counter
@pytest.mark.parametrize("prompt,predicate", [
    ("length between 40 and 60", lambda s: 40 <= len(s) <= 60),
    ("number of 1s between 40 and 60", lambda s: 40 <= ones(s) <= 60),
    ("length at most 2 or at least 90", lambda s: len(s) <= 2 or len(s) >= 90),
])
def test_wide_ranges_are_not_refused(architect, prompt, predicate):
    spec = analyst.analyze(prompt)
    dfa = architect.design(spec)
    assert validator.validate(dfa, spec) == (True, "Passed")
    for symbol in "01":
        for n in range(105):
            assert dfa.accepts(symbol * n) == predicate(symbol * n)


# S1 (A14): the dead state must not take over a removed accept state's name
def test_cleanup_does_not_accept_through_a_reused_name():
    dfa = DFA(states=["q0", "q_dead"], alphabet=["0", "1"],
              transitions={"q0": {}, "q_dead": {"0": "q_dead"}},
              start_state="q0", accept_states=["q_dead"])
    cleaned = cleanup_dfa(dfa, verbose=False)
    assert not any(cleaned.accepts(w) for w in words("01", 4))


# M2: every condition counts, not just the first two
@pytest.mark.parametrize("operator,expected", [("AND", False), ("OR", True)])
def test_truth_uses_every_child(operator, expected):
    children = [LogicSpec(logic_type="CONTAINS", target=t) for t in ("0", "0", "1")]
    if operator == "OR":
        children = [LogicSpec(logic_type="CONTAINS", target=t) for t in ("1", "1", "0")]
    spec = LogicSpec(logic_type=operator, children=children)
    assert validator.get_truth("00", spec) is expected


def run_qa(script, *args):
    return subprocess.run([sys.executable, str(QA_DIR / script), *args], cwd=QA_DIR,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)


def test_batch_verify_reports_refusals_apart_from_failures(tmp_path):
    tests, results = tmp_path / "tests.csv", tmp_path / "results.csv"
    tests.write_text("prompt,category,expected_type,difficulty,must_accept,must_reject,is_contradiction\n"
                     "palindromes,A,CONTAINS,easy,,,false\n"
                     "contains '11',B,CONTAINS,easy,11,0,false\n", encoding="utf-8")
    # a refusal now fails the run unless the caller allows for it
    run = run_qa("batch_verify.py", "--input", str(tests), "--output", str(results), "--max-refused", "1")
    assert run.returncode == 0, run.stderr[-2000:]
    with open(results, encoding="utf-8") as f:
        assert [row["status"] for row in csv.DictReader(f)] == ["REFUSED", "PASS"]

    # a run in which nothing was answered has verified nothing
    tests.write_text("prompt,category,expected_type,difficulty,must_accept,must_reject,is_contradiction\n"
                     "palindromes,A,CONTAINS,easy,,,false\n", encoding="utf-8")
    assert run_qa("batch_verify.py", "--input", str(tests)).returncode == 1


def test_every_generated_prompt_is_answered_and_matches_its_oracle(architect, tmp_path):
    tests = tmp_path / "generated.csv"
    run = run_qa("generate_tests.py", "--output", str(tests), "--count", "600")
    assert run.returncode == 0, run.stderr[-2000:]
    with open(tests, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    problems = []
    for row in rows:
        try:
            dfa = architect.design(analyst.analyze(row["prompt"]))
        except ValueError as refusal:
            problems.append((row["prompt"], str(refusal)))
            continue
        for column, expected in (("must_accept", True), ("must_reject", False)):
            for word in row[column].split(";"):
                if word and set(word) <= set(dfa.alphabet) and dfa.accepts(word) != expected:
                    problems.append((row["prompt"], column, word))
    assert not problems, json.dumps(problems[:5])
