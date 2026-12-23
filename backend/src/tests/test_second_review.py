"""
Regressions found by the second review.

For each blocker many prompts of the same shape are generated. A prompt may be
refused; one that is answered must match a plain Python predicate written here.
"""
import csv
import itertools
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import pytest

from core import oracle
from core.agents import AnalystAgent, ArchitectAgent
from core.oracle import get_oracle_strings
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


def answer(prompt):
    """The spec for a prompt, or None if it is refused with a showable message."""
    try:
        return analyst.analyze(prompt)
    except ValueError as error:
        assert 0 < len(str(error)) < 300, prompt
        return None


def wrong_word(spec, predicate, length=7):
    """
    The first short string on which the spec and the predicate differ, or None.
    Specs are compared through the validator's definitions; the DFAs for a
    sample of them are compared in test_answered_prompts_build_the_right_dfa.
    """
    for word in words(sorted(spec.alphabet), length):
        if validator.get_truth(word, spec) != predicate(word):
            return word
    return None


def wrongly_answered(cases, length=7):
    """(prompt, string) for every answered prompt that disagrees with its predicate."""
    wrong = []
    for prompt, predicate in cases:
        spec = answer(prompt)
        if spec is not None:
            word = wrong_word(spec, predicate, length)
            if word is not None:
                wrong.append((prompt, word))
    return wrong


def answered(prompts):
    return [p for p in prompts if answer(p) is not None]


ones = lambda s: s.count("1")

# (verb phrase for "strings that ...", participle phrase for "strings ...", predicate)
CONDITIONS = [
    ("start with 0", "starting with 0", lambda s: s.startswith("0")),
    ("start with 00", "starting with 00", lambda s: s.startswith("00")),
    ("end with 1", "ending in 1", lambda s: s.endswith("1")),
    ("end with 11", "ending in 11", lambda s: s.endswith("11")),
    ("contain 00", "containing 00", lambda s: "00" in s),
    ("contain 11", "containing 11", lambda s: "11" in s),
    ("have length 2", "of length 2", lambda s: len(s) == 2),
    ("have length 3", "of length 3", lambda s: len(s) == 3),
    ("have length at least 4", "of length at least 4", lambda s: len(s) >= 4),
    ("have an even number of 1s", "with an even number of 1s", lambda s: ones(s) % 2 == 0),
]
PAIRS = list(itertools.permutations(CONDITIONS, 2))


# ---------------------------------------------------------------------------
# B1: "and" between two sets
# ---------------------------------------------------------------------------

B1_QUOTED = [
    "accepts the empty string and strings ending in 1",
    "accept all strings ending in 1 and the empty string",
    "strings of length 2 and strings of length 3",
    "strings ending in 00 and strings ending in 11",
    "strings that start with 0 and strings that end with 1",
    "strings containing 00 and strings containing 11",
]


@pytest.mark.parametrize("prompt", B1_QUOTED)
def test_two_sets_joined_with_and_are_refused(prompt):
    assert answer(prompt) is None


def test_a_later_clause_with_its_own_subject_is_refused():
    subjects = ["strings", "words", "all strings", "those", "all those", "the strings", "any string",
                "every word", "binary strings", "also strings", "the ones"]
    joiners = [" and ", ", and ", " but also ", " and also "]
    prompts = []
    for (v1, p1, _), (v2, p2, _) in PAIRS[::3]:
        for subject, joiner in itertools.product(subjects, joiners):
            prompts.append(f"strings that {v1}{joiner}{subject} that {v2}")
            prompts.append(f"strings {p1}{joiner}{subject} {p2}")
    for _, phrase, _ in CONDITIONS:
        for joiner in joiners:
            prompts.append(f"strings {phrase}{joiner}the empty string")
            prompts.append(f"accepts the empty string{joiner}strings {phrase}")
            prompts.append(f"the empty string{joiner}{phrase}")
            prompts.append(f"strings {phrase}{joiner}odd numbers")
    assert answered(prompts) == []


def test_and_without_a_new_subject_is_an_intersection_or_refused():
    cases = []
    for (v1, p1, a), (v2, p2, b) in PAIRS:
        both = lambda s, a=a, b=b: a(s) and b(s)
        for prompt in (f"strings that {v1} and {v2}", f"strings {p1} and {p2}", f"strings that {v1} and that {v2}"):
            cases.append((prompt, both))
    assert wrongly_answered(cases) == []
    assert len(answered(p for p, _ in cases)) > 100


@pytest.mark.parametrize("prompt", [
    # no string satisfies both halves, so "and" cannot be what was meant
    "strings of length 2 and of length 3",
    "strings of length 2 and length 3",
    "strings of even length and odd length",
    "length at most 2 and at least 5",
    "strings with exactly two 1s and with exactly three 1s",
    "number of 1s at least 3 and length at most 2",
    "strings that start with 0 and start with 1",
    # two beginnings or two endings
    "strings ending in 00 and ending in 11",
    "strings that end with 1 and end with 01",
    "strings starting with 0 and starting with 00",
])
def test_and_that_reads_as_a_union_is_refused(prompt):
    assert answer(prompt) is None


def test_or_between_two_sets_is_a_union():
    cases = []
    for (v1, p1, a), (v2, p2, b) in PAIRS:
        either = lambda s, a=a, b=b: a(s) or b(s)
        cases.append((f"strings {p1} or strings {p2}", either))
        cases.append((f"strings that {v1} or strings that {v2}", either))
    assert wrongly_answered(cases) == []
    assert len(answered(p for p, _ in cases)) == len(cases)


def test_looking_for_a_common_string_stays_quick():
    symbols = ",".join("abcdefghijklmnopqrstuvwxyz0123456789")
    wanted = " and ".join(f"contains '{c * 30}'" for c in "abcdefgh")
    started = time.perf_counter()
    answer(f"over {{{symbols}}}, {wanted}")
    assert time.perf_counter() - started < 3


# ---------------------------------------------------------------------------
# B2: "not the substring X" after starts or ends
# ---------------------------------------------------------------------------

PATTERNS = ["0", "1", "00", "01", "11", "10", "101"]
HEADS = [
    ("strings that start with {}", "starts"), ("strings starting with {}", "starts"),
    ("strings that end with {}", "ends"), ("strings ending in {}", "ends"),
    ("strings that contain {}", "contains"), ("strings containing {}", "contains"),
    ("strings that start with the substring {}", "starts"),
]
NOUNS = ["", "a ", "the ", "substring ", "a substring ", "the substring ", "the sub-string ", "the pattern ",
         "a pattern ", "the string ", "the symbol ", "the letter ", "the digit "]
JOINERS = ["and", "or", "but", "and not", "or not", "but not", "and never"]


def holds(verb, pattern):
    return {"starts": lambda s: s.startswith(pattern), "ends": lambda s: s.endswith(pattern),
            "contains": lambda s: pattern in s}[verb]


def substring_cases():
    for (head, verb), noun, joiner in itertools.product(HEADS, NOUNS, JOINERS):
        for p, q in itertools.product(PATTERNS[:5], PATTERNS):
            if p == q or (noun.endswith(("symbol ", "letter ", "digit ")) and len(q) > 1):
                continue
            # "substring" means containment; any other object repeats the verb
            own = "contains" if "sub" in noun else verb
            first, second = holds(verb, p), holds(own, q)
            negated = joiner.endswith(("not", "never"))
            if joiner.startswith("or"):
                predicate = lambda s, a=first, b=second, n=negated: a(s) or (b(s) != n)
            else:
                predicate = lambda s, a=first, b=second, n=negated: a(s) and (b(s) != n)
            yield f"{head.format(p)} {joiner} {noun}{q}", predicate


def test_the_substring_is_never_read_as_a_beginning_or_an_ending():
    cases = list(substring_cases())
    assert wrongly_answered(cases, length=5) == []
    assert len(answered(p for p, _ in cases)) > 500


@pytest.mark.parametrize("prompt", [
    "strings that start with 1 but not the substring 00",
    "strings starting with 11 and not the substring 0",
    "strings that end with 1 but not a substring 00",
    "strings ending in 0 but not the pattern 11",
    "strings that start with 0 but not the string 11",
    "strings that start with 1 or not the substring 00",
    "starts with 1 or the substring 00",
    "begin or end with 00 or the substring 11",
    # "not 00" adds nothing after "starts with 1", so something else was meant
    "starts with 1 but not 00",
    "ends with 0 and not 1",
    "starts with 1 but not a 11",
    "starts with 1 but not substring 00",
    "starts with the substring 00 or the substring 11",
])
def test_an_unclear_object_after_a_beginning_or_ending_is_refused(prompt):
    assert answer(prompt) is None


# ---------------------------------------------------------------------------
# B3: "zero or more X" with no verb
# ---------------------------------------------------------------------------

def test_a_count_range_without_a_verb_is_refused():
    leads = ["accepts", "accept", "", "a dfa for", "a dfa that accepts", "accepts only", "strings of",
             "accept strings of", "strings consisting of", "accepts strings consisting of", "strings made of",
             "strings made up of", "language of", "recognizes"]
    counts = ["zero or more", "0 or more", "one or more", "1 or more", "two or more", "3 or fewer", "2 or less"]
    objects = ["a's", "as", "1s", "0s", "ones", "zeros", "'a'", "'ab'", "occurrences of a", "letter a",
               "symbol 1", "a symbols"]
    prompts = [f"{lead} {count} {obj}".strip() for lead, count, obj in itertools.product(leads, counts, objects)]
    prompts += ["starts with 1 and zero or more 0s", "ends with 1 and one or more 0s"]
    prompts += ["accepts at least zero a's", "at least 0 1s", "strings of at least 0 a's"]
    prompts += [f"{lead} {count} a's" for lead in ["strings of", "accepts strings of"]
                for count in ["exactly 3", "at least 2", "at most 2"]]
    assert answered(prompts) == []


def test_a_count_range_after_with_or_containing_is_answered():
    verbs = ["strings with", "strings containing", "contains", "strings that have", "strings that contain",
             "accepts strings containing", "strings having"]
    cases = []
    for verb, (count, test) in itertools.product(verbs, [
            ("one or more", lambda n: n >= 1), ("two or more", lambda n: n >= 2), ("2 or fewer", lambda n: n <= 2)]):
        cases.append((f"{verb} {count} 1s", lambda s, test=test: test(s.count("1"))))
        cases.append((f"{verb} {count} a's", lambda s, test=test: test(s.count("a"))))
    assert wrongly_answered(cases) == []
    assert len(answered(p for p, _ in cases)) == len(cases)


# ---------------------------------------------------------------------------
# M1, consecutive, alphabets, negated numbers
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("contraction", ["hasn't", "haven't", "hadn't", "wasn't", "weren't", "couldn't", "hasn\u2019t"])
def test_a_contraction_is_not_an_opening_quote(contraction):
    with pytest.raises(ValueError) as error:
        analyst.analyze(f"strings that {contraction} got 00")
    assert "quotation" not in str(error.value)


@pytest.mark.parametrize("prompt", [
    f"{verb} {word} {pattern}"
    for verb in ("containing", "contains", "has", "with", "no", "does not contain")
    for word in ("consecutive", "adjacent", "two consecutive")
    for pattern in ("01", "ab", "10", "abc")
] + ["containing consecutive '01'", "contains consecutive 'ab'", "does not contain consecutive '01'"])
def test_a_consecutive_pattern_that_could_be_a_substring_is_refused(prompt):
    assert answer(prompt) is None


def test_a_clear_run_is_still_answered():
    cases = [
        ("contains two consecutive '01'", lambda s: "0101" in s),
        ("no consecutive '01'", lambda s: "0101" not in s),
        ("contains no consecutive 'ab'", lambda s: "abab" not in s),
        ("does not contain two consecutive '10'", lambda s: "1010" not in s),
        ("contains consecutive 0s", lambda s: "00" in s),
        ("containing consecutive ones", lambda s: "11" in s),
    ]
    assert wrongly_answered(cases, length=8) == []
    assert len(answered(p for p, _ in cases)) == len(cases)


def test_an_alphabet_is_not_guessed():
    symbols = ["2", "23", "9", "102", "A", "AB", "Ab", "x", "z", "d", "c", "cc", "ac", "bc", "hello", "a2"]
    templates = ["contains '{}'", "starts with '{}'", "ends with '{}'", "does not contain '{}'"]
    prompts = [t.format(s) for t, s in itertools.product(templates, symbols)]
    prompts += ["starts with A", "contains 23", "exactly 2 is", "at least 2 is", "number of x's is even",
                "even number of 2s"]
    assert answered(prompts) == []


@pytest.mark.parametrize("prompt,alphabet", [
    ("contains '01'", "01"), ("ends with 'a'", "ab"), ("starts with b", "ab"), ("contains 'abc'", "abc"),
    ("starts with 'a' and ends with '1'", "01ab"), ("over {2,3}, contains '23'", "23"),
    ("over {A,b}, starts with A", "Ab"), ("over {e,h,l,o}, contains 'hello'", "ehlo"),
    ("over {a,c}, ends with c", "ac"),
])
def test_conventional_and_declared_alphabets(prompt, alphabet):
    assert sorted(analyst.analyze(prompt).alphabet) == sorted(alphabet)


def test_a_negated_number_clause_has_the_same_scope_as_other_negations():
    for prompt in ["numbers that are not even and divisible by 3", "numbers that are not odd and divisible by 3",
                   "binary numbers that are not even or divisible by 3"]:
        assert answer(prompt) is None, prompt
    value = lambda s: int(s, 2) if s else 0
    cases = [
        ("numbers that are not even", lambda s: value(s) % 2 == 1),
        ("numbers that are not even but divisible by 3", lambda s: value(s) % 2 == 1 and value(s) % 3 == 0),
        ("numbers that are not even and are divisible by 3", lambda s: value(s) % 2 == 1 and value(s) % 3 == 0),
        ("numbers that are odd and divisible by 3", lambda s: value(s) % 2 == 1 and value(s) % 3 == 0),
    ]
    assert wrongly_answered(cases) == []
    assert len(answered(p for p, _ in cases)) == len(cases)


@pytest.mark.parametrize("prompt,predicate", [
    ("strings that start with 0 and end with 1", lambda s: s.startswith("0") and s.endswith("1")),
    ("strings that start with 1 but not 11", lambda s: s.startswith("1") and not s.startswith("11")),
    ("strings that end with 0 but not 00", lambda s: s.endswith("0") and not s.endswith("00")),
    ("contains 00 but not the substring 11", lambda s: "00" in s and "11" not in s),
    ("contains the substring 00 or the substring 11", lambda s: "00" in s or "11" in s),
    ("strings with the substring 00 or substring 11", lambda s: "00" in s or "11" in s),
    ("substring 'ab'", lambda s: "ab" in s),
    ("ends with the letter a or the letter b", lambda s: s.endswith(("a", "b"))),
    ("strings ending in 00 or strings ending in 11", lambda s: s.endswith(("00", "11"))),
    ("strings with one or more 1s", lambda s: "1" in s),
])
def test_answered_prompts_build_the_right_dfa(architect, prompt, predicate):
    spec = analyst.analyze(prompt)
    dfa = architect.design(spec)
    for word in words(sorted(dfa.alphabet), len(dfa.states) + 2):
        assert dfa.accepts(word) == predicate(word), f"{prompt!r}: wrong answer on {word!r}"
    assert validator.validate(dfa, spec) == (True, "Passed")


# ---------------------------------------------------------------------------
# S1: a QA run must not pass while checking almost nothing
# ---------------------------------------------------------------------------

HEADER = "prompt,category,expected_type,difficulty,must_accept,must_reject,is_contradiction\n"
ANSWERABLE = "contains '11',B,CONTAINS,easy,11,0,false\n"


def run_python(*args):
    return subprocess.run([sys.executable, *args], cwd=QA_DIR, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=600)


def test_a_run_of_mostly_refusals_fails(tmp_path):
    tests = tmp_path / "tests.csv"
    gibberish = "".join(f"gibberish number {n},A,CONTAINS,easy,,,false\n" for n in range(30))
    tests.write_text(HEADER + ANSWERABLE + gibberish, encoding="utf-8")
    assert run_python("batch_verify.py", "--input", str(tests)).returncode == 1
    assert run_python("batch_verify.py", "--input", str(tests), "--max-refused", "30").returncode == 0
    pipeline = ["run_qa_pipeline.py", "--skip-gen", "--input", str(tests), "--output-dir", str(tmp_path / "out")]
    assert run_python(*pipeline).returncode == 1
    assert run_python(*pipeline, "--max-refused", "30").returncode == 0


def test_a_builder_error_is_not_counted_as_a_refusal(tmp_path):
    tests = tmp_path / "tests.csv"
    tests.write_text(HEADER + ANSWERABLE, encoding="utf-8")
    script = ("import sys; from unittest.mock import patch; import batch_verify; from core import agents\n"
              "boom = patch.object(agents.ArchitectAgent, 'design', side_effect=ValueError('boom'))\n"
              "with boom:\n"
              "    result = batch_verify._worker_run_test((0, {'prompt': \"contains '11'\"}))\n"
              "print('STATUS', result['status'])")
    run = run_python("-c", script)
    assert run.returncode == 0, run.stderr[-2000:]
    assert "STATUS ERROR" in run.stdout


# ---------------------------------------------------------------------------
# The QA oracle must compare the expected strings of a CSV case
# ---------------------------------------------------------------------------

def verify_rows(tmp_path, *rows):
    """Run batch_verify on the rows; return (exit code, status of each row)."""
    tests, results = tmp_path / "rows.csv", tmp_path / "rows_results.csv"
    tests.write_text(HEADER + "".join(row + "\n" for row in rows), encoding="utf-8")
    run = run_python("batch_verify.py", "--input", str(tests), "--output", str(results))
    with open(results, encoding="utf-8") as f:
        return run.returncode, [row["status"] for row in csv.DictReader(f)]


@pytest.mark.parametrize("row", [
    # the CI self-test row: the DFA accepts 01, the case says it must not
    "ends with '01',selftest,ENDS_WITH,easy,,01,false",
    "ends with '01',selftest,ENDS_WITH,easy,10,,false",
    "ends with '01',selftest,ENDS_WITH,easy,01;11,00,false",
    # a symbol the DFA does not have is a string it does not accept
    "ends with '01',selftest,ENDS_WITH,easy,c01,,false",
    # the empty string, listed inside a non-empty field, is still checked
    "ends with '01',selftest,ENDS_WITH,easy,;01,,false",
    # nothing to compare with: a prompt alone, or a type that needs strings written out
    "ends with '01',selftest,,easy,,,false",
    "strings of length 3,selftest,EXACT_LENGTH,easy,,,false",
    # "contradiction" claims no string is accepted; the listed strings are still compared
    "ends with '01',selftest,ENDS_WITH,easy,10,01,true",
    "ends with '01',selftest,ENDS_WITH,easy,01,,true",
    "ends with '01',selftest,ENDS_WITH,easy,,,true",
])
def test_a_wrong_expectation_fails_the_run(tmp_path, row):
    assert verify_rows(tmp_path, row) == (1, ["ORACLE_FAIL"])


@pytest.mark.parametrize("row", [
    "ends with '01',A,ENDS_WITH,easy,,10,false",
    "ends with '01',A,ENDS_WITH,easy,01,,false",
    "ends with '01',A,ENDS_WITH,easy,,,false",
    "ends with '01',A,ENDS_WITH,easy,101;001,;10,false",
])
def test_a_right_or_empty_expectation_passes(tmp_path, row):
    assert verify_rows(tmp_path, row) == (0, ["PASS"])


@pytest.mark.parametrize("op,target,alphabet", [
    ("EXACT_LENGTH", "2", "01"), ("EXACT_LENGTH", "12", "ab"), ("DIVISIBLE_BY", "8", "012"),
    ("DIVISIBLE_BY", "45", "012"), ("DIVISIBLE_BY", "39", "01"), ("CONTAINS", "ab", "ab"),
])
def test_oracle_strings_stay_inside_the_alphabet(op, target, alphabet):
    """A numeric target such as "2" is not itself a string over {0,1}."""
    for _ in range(30):
        accept, reject = get_oracle_strings(op, target, list(alphabet))
        assert not [s for s in accept + reject if set(s) - set(alphabet)]


def test_composite_and_never_expects_an_accepted_string_to_be_rejected():
    # when the second condition rejects nothing, the first one's rejects are used
    def fake(op, pattern, alphabet):
        return (["1"], ["0"]) if op == "STARTS_WITH" else (["1"], [])

    with patch.object(oracle, "get_oracle_strings", fake):
        _, reject = oracle.CompositeOracleSolver.solve_composite(
            "and", "STARTS_WITH", "1", ["0", "1"], "ENDS_WITH", "1", ["0", "1"])
    assert reject == ["0"]
