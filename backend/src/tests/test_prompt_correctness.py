"""
Correctness of the whole English -> DFA path.

Every expected language here is written as a plain Python predicate that shares
nothing with the parser, the builders or the validator, and is compared with the
DFA on all strings up to a length greater than its number of states.
"""
import itertools
import time
from unittest.mock import MagicMock, patch

import pytest

from core import agents
from core.agents import AnalystAgent, ArchitectAgent
from core.limits import PromptError
from core.models import DFA, LogicSpec
from core.validator import DeterministicValidator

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


def assert_language(dfa: DFA, predicate, min_length: int = 0):
    """Compare on every string up to a length above the number of states."""
    length = max(len(dfa.states) + 1, min_length)
    for word in words(sorted(dfa.alphabet), length):
        assert dfa.accepts(word) == predicate(word), f"wrong answer on {word!r}"


def value(word, base):
    return int(word, base) if word else 0


ones = lambda s: s.count("1")
zeros = lambda s: s.count("0")


# (prompt, alphabet, expected language, length to check at least up to)
PROMPTS = [
    # A01: negation
    ("don't start with '1'", "01", lambda s: not s.startswith("1"), 0),
    ("don't start with 1", "01", lambda s: not s.startswith("1"), 0),
    ("do not end in 00", "01", lambda s: not s.endswith("00"), 0),
    ("never contains '11'", "01", lambda s: "11" not in s, 0),
    ("not divisible by 3", "01", lambda s: value(s, 2) % 3 != 0, 0),
    ("strings that are not divisible by 3", "01", lambda s: value(s, 2) % 3 != 0, 0),
    ("does not have an even number of 1s", "01", lambda s: ones(s) % 2 == 1, 0),
    ("length is not 3", "01", lambda s: len(s) != 3, 0),
    ("number of 1s is not divisible by 3", "01", lambda s: ones(s) % 3 != 0, 0),
    ("strings containing '01' but not ending with 1", "01", lambda s: "01" in s and not s.endswith("1"), 0),
    # A02: counting a symbol
    ("exactly 2 ones", "01", lambda s: ones(s) == 2, 6),
    ("at least 2 ones", "01", lambda s: ones(s) >= 2, 0),
    ("at most 2 ones", "01", lambda s: ones(s) <= 2, 0),
    ("no more than 2 ones", "01", lambda s: ones(s) <= 2, 0),
    ("more than 1 zero", "01", lambda s: zeros(s) > 1, 0),
    ("number of 1s between 1 and 3", "01", lambda s: 1 <= ones(s) <= 3, 7),
    ("contains 1 at least twice", "01", lambda s: ones(s) >= 2, 0),
    ("contains at least one 1 and at most two 0s", "01", lambda s: ones(s) >= 1 and zeros(s) <= 2, 0),
    # A03: length is not the value of the number
    ("length divisible by 3", "01", lambda s: len(s) % 3 == 0, 0),
    ("strings whose length is a multiple of 4", "01", lambda s: len(s) % 4 == 0, 0),
    # A04: prompts that used to become "contains 1"
    ("strings with no '1'", "01", lambda s: "1" not in s, 0),
    ("odd binary numbers", "01", lambda s: value(s, 2) % 2 == 1, 0),
    ("even binary numbers", "01", lambda s: value(s, 2) % 2 == 0, 0),
    ("more than 2 characters", "01", lambda s: len(s) > 2, 0),
    ("fewer than 3 characters", "01", lambda s: len(s) < 3, 0),
    ("empty string only", "01", lambda s: s == "", 0),
    # A05: compound prompts keep every part
    ("even number of 1s and ending in 0", "01", lambda s: ones(s) % 2 == 0 and s.endswith("0"), 0),
    ("start and end with 1", "01", lambda s: s.startswith("1") and s.endswith("1"), 0),
    ("strings that start or end with 0", "01", lambda s: s.startswith("0") or s.endswith("0"), 0),
    ("contains 00 or 11", "01", lambda s: "00" in s or "11" in s, 0),
    ("starts with 1 or a 0", "01", lambda s: s != "", 0),
    ("even number of 0s and odd number of 1s", "01", lambda s: zeros(s) % 2 == 0 and ones(s) % 2 == 1, 0),
    # the textbook reading, "each of them"; this wording was refused at first
    ("even number of 0s and 1s", "01", lambda s: zeros(s) % 2 == 0 and ones(s) % 2 == 0, 0),
    ("does not start with 0 and ends with 1", "01", lambda s: not s.startswith("0") and s.endswith("1"), 0),
    ("length at least 2 and at most 4", "01", lambda s: 2 <= len(s) <= 4, 0),
    ("length greater than or equal to 2 and less than or equal to 4", "01", lambda s: 2 <= len(s) <= 4, 0),
    ("length between 2 and 4", "01", lambda s: 2 <= len(s) <= 4, 0),
    # A07: the declared alphabet is used
    ("over {a,b,c} containing 'ab'", "abc", lambda s: "ab" in s, 0),
    ("For strings over alphabet {a, b, c}, does not contain 'c'", "abc", lambda s: "c" not in s, 0),
    ("In the ternary system, free of '00'", "012", lambda s: "00" not in s, 0),
    ("ternary strings divisible by 4", "012", lambda s: value(s, 3) % 4 == 0, 0),
    ("For decimal digits, divisible by 3", "0123456789", lambda s: value(s, 10) % 3 == 0, 0),
    # A08
    ("product is odd", "01", lambda s: all(c == "1" for c in s), 0),
    ("product is even", "01", lambda s: "0" in s, 0),
    # A11
    ("number of 1s mod 3 = 2", "01", lambda s: ones(s) % 3 == 2, 0),
    # A12
    ("no consecutive 1s", "01", lambda s: "11" not in s, 0),
    ("no consecutive '01'", "01", lambda s: "0101" not in s, 0),
    ("contains consecutive 0s", "01", lambda s: "00" in s, 0),
    # everyday wording
    ("Design a DFA that accepts all binary strings that do not contain 101.", "01", lambda s: "101" not in s, 0),
    ("strings of length 3", "01", lambda s: len(s) == 3, 0),
    ("strings of even length", "01", lambda s: len(s) % 2 == 0, 0),
    ("contains a 1", "01", lambda s: "1" in s, 0),
    ("starts with a", "ab", lambda s: s.startswith("a"), 0),
    ("left-anchored by 'ab'", "ab", lambda s: s.startswith("ab"), 0),
    ("has no prefix 'ab'", "ab", lambda s: not s.startswith("ab"), 0),
    ("number of 'a' mod 4 is 1", "ab", lambda s: s.count("a") % 4 == 1, 0),
    ("starts with 'a' and ends with '0'", "01ab", lambda s: s.startswith("a") and s.endswith("0"), 6),
]


@pytest.mark.parametrize("prompt,alphabet,predicate,length", PROMPTS, ids=[p[0] for p in PROMPTS])
def test_prompt_gives_the_right_dfa(architect, prompt, alphabet, predicate, length):
    spec = analyst.analyze(prompt)
    dfa = architect.design(spec)
    assert sorted(dfa.alphabet) == sorted(alphabet)
    assert_language(dfa, predicate, length)
    assert validator.validate(dfa, spec) == (True, "Passed")


REFUSED = [
    # A04
    "palindromes", "hello", "every 0 is followed by 1",
    # A06: not regular
    "equal number of 0s and 1s", "more 0s than 1s", "number of a's equals number of b's",
    # A13
    "divisible by 0", "length mod 0 is 0", "number of 1s mod 3 = 5",
    # B01
    "strings of length 1000000", "divisible by 200000", "at least 99999999999999999999 ones",
    # ambiguous
    "does not contain 00 or 11", "strings that don't start with a and contain b", "no 'a' and 'b'",
    "starts with 0 and ends with 1 or has length 3", "contains two 1s",
    "exactly 5", "not without 1", "starts with 0 and 1", "contains zero or one 1s",
    # words that would otherwise be dropped
    "starts with vowel", "ends with 1 only", "contains only 1s", "contains b or only a",
    "starts with 1 or every 0", "starts with 1 followed by 0", "contains 01 at the end",
    "all strings except 111", "second symbol is 1", "third symbol from the end is 1",
    "prime number of 1s", "divisible by 3 in reverse", "multiple of 3 ones",
    "it is not the case that it contains 1", "count mod 40 is 0", "doesn't start with",
    # alphabet problems
    "contains '2' over {a,b}", "divisible by 3 over {a,b}", "divisible by 3 or contains 2",
    "starts with 'a b'", "starts with 'abc", "",
]


@pytest.mark.parametrize("prompt", REFUSED)
def test_prompt_is_refused_with_a_message(prompt):
    with pytest.raises(ValueError) as error:
        analyst.analyze(prompt)
    assert 0 < len(str(error.value)) < 300


def test_cap_messages_are_clear():
    with pytest.raises(PromptError, match="Numbers above 100"):
        analyst.analyze("strings of length 101")
    with pytest.raises(PromptError, match="not a regular language"):
        analyst.analyze("equal number of 0s and 1s")


# ---------------------------------------------------------------------------
# B01: size caps, before anything is built
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("prompt", ["strings of length 1000000", "divisible by 200000"])
def test_oversized_prompts_are_refused_quickly(prompt):
    started = time.perf_counter()
    with pytest.raises(ValueError):
        analyst.analyze(prompt)
    assert time.perf_counter() - started < 1


@pytest.mark.parametrize("logic_type,target", [
    ("EXACT_LENGTH", "1000000"), ("MIN_LENGTH", "1000000"), ("MAX_LENGTH", "1000000"),
    ("DIVISIBLE_BY", "200000"), ("LENGTH_MOD", "0:200000"), ("COUNT_MOD", "1:0:200000"),
    ("MIN_COUNT", "1:200000"), ("MAX_COUNT", "1:200000"), ("CONTAINS", "1" * 51),
])
def test_design_refuses_oversized_specs_and_caches_nothing(architect, logic_type, target):
    architect.cache.set.reset_mock()
    with pytest.raises(ValueError):
        architect.design(LogicSpec(logic_type=logic_type, target=target))
    architect.cache.set.assert_not_called()


def test_large_alphabet_products_are_refused(architect):
    spec = analyst.analyze("over {a,b,c,d,e,f,g,h,i,j,k,l,m,n,o,p,q,r,s,t}, "
                           "number of a's at most 42 and number of b's at most 42")
    started = time.perf_counter()
    with pytest.raises(ValueError, match="too large"):
        architect.design(spec)
    assert time.perf_counter() - started < 1


def test_too_many_conditions_are_refused():
    with pytest.raises(ValueError, match="At most 8"):
        analyst.analyze(" and ".join(["even number of 1s"] * 9))


# ---------------------------------------------------------------------------
# A15: failed builds are errors, never cached; the cache follows the code
# ---------------------------------------------------------------------------

def test_failed_build_raises_and_is_not_cached(architect):
    architect.cache.set.reset_mock()
    with patch.object(agents, "build_exact_length_dfa", side_effect=ValueError("cap reached")):
        with pytest.raises(ValueError, match="cap reached"):
            architect.design(LogicSpec(logic_type="EXACT_LENGTH", target="3"))
    architect.cache.set.assert_not_called()


def test_unexpected_builder_error_propagates(architect):
    with patch.object(agents, "build_exact_length_dfa", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError, match="boom"):
            architect.design(LogicSpec(logic_type="EXACT_LENGTH", target="3"))


def test_cache_key_changes_with_the_code(architect):
    before = architect._get_atomic_spec_hash("CONTAINS", "1", ("0", "1"))
    with patch.object(agents, "CODE_VERSION", "another version"):
        assert architect._get_atomic_spec_hash("CONTAINS", "1", ("0", "1")) != before


# ---------------------------------------------------------------------------
# A09, A10, A11: what "valid" means
# ---------------------------------------------------------------------------

def accept_everything(alphabet=("0", "1")):
    return DFA(states=["q"], alphabet=list(alphabet), transitions={"q": {c: "q" for c in alphabet}},
               start_state="q", accept_states=["q"])


def test_accept_everything_is_not_maximum_length_5():
    ok, message = validator.validate(accept_everything(), analyst.analyze("maximum length 5"))
    assert not ok
    assert "'000000'" in message


def test_wrong_answer_only_on_long_strings_is_found(architect):
    """A DFA for "length at most 50" is not one for "length at most 51"."""
    dfa = architect.design(analyst.analyze("maximum length 50"))
    ok, message = validator.validate(dfa, analyst.analyze("maximum length 51"))
    assert not ok
    assert "0" * 51 in message


def test_spec_from_a_language_model_is_never_valid(architect, mock_ollama_response):
    mock_ollama_response.return_value = '{"logic_type": "CONTAINS", "target": "1"}'
    spec = analyst.analyze("something the parser does not know")
    assert spec.unverified
    ok, message = validator.validate(architect.design(spec), spec)
    assert not ok
    assert message.startswith("Not checked")


def test_unknown_condition_is_not_valid():
    ok, message = validator.validate(accept_everything(), LogicSpec(logic_type="PALINDROME"))
    assert not ok
    assert message.startswith("Not checked")


def test_alphabet_mismatch_is_not_valid():
    spec = LogicSpec(logic_type="MIN_LENGTH", target="0", alphabet=["a", "b", "c"])
    assert not validator.validate(accept_everything("ab"), spec)[0]


def test_count_mod_is_not_read_backwards():
    spec = analyst.analyze("number of 1s mod 3 = 2")
    assert not validator.get_truth("1", spec)
    assert validator.get_truth("11", spec)


# ---------------------------------------------------------------------------
# Every builder against a reference predicate
# ---------------------------------------------------------------------------

def patterns(alphabet="01", longest=3):
    return [p for p in words(alphabet, longest) if p]


def builder_cases():
    """(logic_type, target, alphabet, expected language, minimum length)"""
    for p in patterns():
        yield "STARTS_WITH", p, "01", lambda s, p=p: s.startswith(p), 7
        yield "ENDS_WITH", p, "01", lambda s, p=p: s.endswith(p), 7
        yield "CONTAINS", p, "01", lambda s, p=p: p in s, 7
        yield "NOT_STARTS_WITH", p, "01", lambda s, p=p: not s.startswith(p), 7
        yield "NOT_ENDS_WITH", p, "01", lambda s, p=p: not s.endswith(p), 7
        yield "NOT_CONTAINS", p, "01", lambda s, p=p: p not in s, 7
        yield "NO_CONSECUTIVE", p, "01", lambda s, p=p: p + p not in s, 8
    for p in ["a", "abc", "aab", "cac"]:
        yield "STARTS_WITH", p, "abc", lambda s, p=p: s.startswith(p), 0
        yield "ENDS_WITH", p, "abc", lambda s, p=p: s.endswith(p), 0
        yield "CONTAINS", p, "abc", lambda s, p=p: p in s, 0
        yield "NO_CONSECUTIVE", p[:2], "abc", lambda s, p=p[:2]: p + p not in s, 0
    for n in range(6):
        yield "EXACT_LENGTH", str(n), "01", lambda s, n=n: len(s) == n, 0
        yield "MIN_LENGTH", str(n), "01", lambda s, n=n: len(s) >= n, 0
        yield "MAX_LENGTH", str(n), "01", lambda s, n=n: len(s) <= n, 0
        yield "MIN_COUNT", f"1:{n}", "01", lambda s, n=n: ones(s) >= n, 8
        yield "MAX_COUNT", f"1:{n}", "01", lambda s, n=n: ones(s) <= n, 8
    for k in range(1, 6):
        for r in range(k):
            yield "LENGTH_MOD", f"{r}:{k}", "01", lambda s, r=r, k=k: len(s) % k == r, 0
            yield "COUNT_MOD", f"0:{r}:{k}", "01", lambda s, r=r, k=k: zeros(s) % k == r, 8
    yield "EVEN_COUNT", "1", "01", lambda s: ones(s) % 2 == 0, 0
    yield "ODD_COUNT", "1", "01", lambda s: ones(s) % 2 == 1, 0
    yield "EVEN_NUMBER", "", "01", lambda s: value(s, 2) % 2 == 0, 0
    for k in range(1, 9):
        yield "DIVISIBLE_BY", str(k), "01", lambda s, k=k: value(s, 2) % k == 0, 0
        yield "NOT_DIVISIBLE_BY", str(k), "01", lambda s, k=k: value(s, 2) % k != 0, 0
    for k in range(1, 6):
        yield "DIVISIBLE_BY", str(k), "012", lambda s, k=k: value(s, 3) % k == 0, 0
    yield "DIVISIBLE_BY", "3", "0123456789", lambda s: value(s, 10) % 3 == 0, 0
    yield "DIVISIBLE_BY", "2", "0123456789abcdef", lambda s: value(s, 16) % 2 == 0, 0
    yield "PRODUCT_EVEN", "", "01", lambda s: "0" in s, 0
    yield "PRODUCT_ODD", "", "01", lambda s: "0" not in s, 0
    yield "PRODUCT_EVEN", "", "123", lambda s: "2" in s, 0
    yield "PRODUCT_ODD", "", "123", lambda s: "2" not in s, 0


CASES = list(builder_cases())


@pytest.mark.parametrize("logic_type,target,alphabet,predicate,length", CASES,
                         ids=[f"{c[0]}-{c[1]}-{c[2]}" for c in CASES])
def test_builder_matches_reference(architect, logic_type, target, alphabet, predicate, length):
    spec = LogicSpec(logic_type=logic_type, target=target, alphabet=list(alphabet))
    dfa = architect.design(spec)
    assert_language(dfa, predicate, length)
    # The validator has its own two definitions; both must agree with the predicate.
    for word in words(alphabet, 3):
        assert validator.get_truth(word, spec) == predicate(word), f"get_truth on {word!r}"
    assert validator.validate(dfa, spec) == (True, "Passed")


COMBINED = [
    ("AND", [("STARTS_WITH", "1"), ("ENDS_WITH", "0")], lambda s: s.startswith("1") and s.endswith("0")),
    ("OR", [("CONTAINS", "00"), ("EXACT_LENGTH", "3")], lambda s: "00" in s or len(s) == 3),
    ("AND", [("DIVISIBLE_BY", "3"), ("ODD_COUNT", "1")], lambda s: value(s, 2) % 3 == 0 and ones(s) % 2 == 1),
    ("OR", [("MAX_COUNT", "1:1"), ("LENGTH_MOD", "0:3")], lambda s: ones(s) <= 1 or len(s) % 3 == 0),
    ("NOT", [("CONTAINS", "01")], lambda s: "01" not in s),
    ("AND", [("CONTAINS", "1"), ("CONTAINS", "0"), ("MAX_LENGTH", "3")],
     lambda s: "1" in s and "0" in s and len(s) <= 3),
]


@pytest.mark.parametrize("operator,children,predicate", COMBINED)
def test_combined_conditions_match_reference(architect, operator, children, predicate):
    spec = LogicSpec(logic_type=operator, children=[LogicSpec(logic_type=t, target=v) for t, v in children])
    dfa = architect.design(spec)
    assert_language(dfa, predicate, 8)
    assert validator.validate(dfa, spec) == (True, "Passed")
    # Flipping any state of the minimal DFA changes the language, and is caught.
    for state in dfa.states:
        flipped = DFA(states=dfa.states, alphabet=dfa.alphabet, transitions=dfa.transitions,
                      start_state=dfa.start_state,
                      accept_states=sorted(set(dfa.accept_states) ^ {state}))
        assert not validator.validate(flipped, spec)[0]
