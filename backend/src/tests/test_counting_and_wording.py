"""
Arithmetic on how often symbols occur, and wordings the past paper test could not read.

Each sentence is checked against a yes/no rule written in plain Python, which
shares nothing with the app.
"""
import pytest

from core.architect import ArchitectAgent
from core.limits import PromptError
from core.models import DFA, LogicSpec
from core.prompt_parser import parse_prompt
from core.teaching.meanings import describe
from core.validator import DeterministicValidator
from tests.test_prompt_correctness import words
from tests.test_teaching_explain import check_explanation

validator = DeterministicValidator()


def build(prompt):
    spec = parse_prompt(prompt)
    dfa = ArchitectAgent(model_name="test").design(spec)
    ok, message = validator.validate(dfa, spec)
    assert ok, message
    return spec, dfa


def a(w):
    return w.count("a")


def b(w):
    return w.count("b")


def check(prompt, alphabet, predicate, length):
    spec, dfa = build(prompt)
    assert sorted(dfa.alphabet) == sorted(alphabet)
    for word in words(sorted(alphabet), length):
        assert dfa.accepts(word) == predicate(word), f"wrong answer on {word!r}"
        assert validator.get_truth(word, spec) == predicate(word), f"wrong truth for {word!r}"


COUNTING = [
    ("strings where the number of a mod 3 is not equal to the number of b mod 2", "ab",
     lambda w: a(w) % 3 != b(w) % 2),
    ("strings where the number of a mod 3 is not equal to the number of b mod 3", "ab",
     lambda w: a(w) % 3 != b(w) % 3),
    ("strings where the number of a mod 3 is less than the number of b mod 3", "ab",
     lambda w: a(w) % 3 < b(w) % 3),
    ("strings where the number of a mod 3 equals the number of b mod 3", "ab",
     lambda w: a(w) % 3 == b(w) % 3),
    ("strings where the number of a plus twice the number of b, mod 3, is less than 2", "ab",
     lambda w: (a(w) + 2 * b(w)) % 3 < 2),
    ("strings over a,b where the number of a minus three times the number of b, mod 3, is 2", "ab",
     lambda w: (a(w) - 3 * b(w)) % 3 == 2),
    ("strings where the number of a plus three times the number of b is odd", "ab",
     lambda w: (a(w) + 3 * b(w)) % 2 == 1),
    ("strings where the number of a plus the number of b is divisible by 3", "ab",
     lambda w: len(w) % 3 == 0),
    ("strings where the difference between the number of a and the number of b is odd", "ab",
     lambda w: abs(a(w) - b(w)) % 2 == 1),
    ("strings where the difference between the number of 0s and the number of 1s is divisible by 3", "01",
     lambda w: abs(w.count("0") - w.count("1")) % 3 == 0),
    ("strings where the number of a times the number of b is even", "ab",
     lambda w: a(w) * b(w) % 2 == 0),
    ("strings where the number of a times the number of b is odd", "ab",
     lambda w: a(w) * b(w) % 2 == 1),
    ("strings where the number of a mod 2 is not equal to the number of b mod 2 and ends with a", "ab",
     lambda w: a(w) % 2 != b(w) % 2 and w.endswith("a")),
    ("a's followed by b's where the number of a times the number of b is even and the total length is odd", "ab",
     lambda w: "ba" not in w and a(w) * b(w) % 2 == 0 and len(w) % 2 == 1),
    ("strings over 1,2,3 where the sum of the digits is divisible by 6", "123",
     lambda w: sum(map(int, w)) % 6 == 0),
    ("strings of b whose length is 2i+5k", "b",
     lambda w: any((len(w) - 5 * k) % 2 == 0 for k in range(len(w) // 5 + 1))),
]


@pytest.mark.parametrize("prompt,alphabet,predicate", COUNTING, ids=[c[0] for c in COUNTING])
def test_arithmetic_on_counts(prompt, alphabet, predicate):
    check(prompt, alphabet, predicate, {1: 30, 2: 9, 3: 7}[len(alphabet)])


WORDING = [
    ("strings of a whose length is divisible by 3 or leaves remainder 1 when divided by 5", "a",
     lambda w: len(w) % 3 == 0 or len(w) % 5 == 1),
    ("strings of a whose length leaves remainder 1 when divided by 3 or by 5", "a",
     lambda w: len(w) % 3 == 1 or len(w) % 5 == 1),
    ("strings of a whose length is divisible by 3 but not by 5", "a",
     lambda w: len(w) % 3 == 0 and len(w) % 5 != 0),
    ("strings of a whose length is divisible by 2 or by 7", "a", lambda w: len(w) % 2 == 0 or len(w) % 7 == 0),
    ("strings of a whose length is not 4", "a", lambda w: len(w) != 4),
    ("strings over a,b where every b has an a just before it and an a just after it", "ab",
     lambda w: all(0 < i < len(w) - 1 and w[i - 1] == "a" == w[i + 1] for i, c in enumerate(w) if c == "b")),
    ("strings over {a,b,c} where every c has an a immediately before it", "abc",
     lambda w: all(i > 0 and w[i - 1] == "a" for i, c in enumerate(w) if c == "c")),
    ("binary strings that do not contain 01 or 10", "01", lambda w: "01" not in w and "10" not in w),
    ("strings over a,b that do not contain aa or bb", "ab", lambda w: "aa" not in w and "bb" not in w),
    ("strings over a,b that do not contain ab or ba", "ab", lambda w: "ab" not in w and "ba" not in w),
    ("does not contain 00 or 11", "01", lambda w: "00" not in w and "11" not in w),
    ("starts with 1 and does not contain 000 or 010", "01",
     lambda w: w.startswith("1") and "000" not in w and "010" not in w),
    ("strings that do not include either 00 or 11", "01", lambda w: "00" not in w and "11" not in w),
    ("binary strings where 0 and 1 alternate", "01", lambda w: "00" not in w and "11" not in w),
    ("0s and 1s alternate", "01", lambda w: "00" not in w and "11" not in w),
    ("strings over {a,b} with an odd number of a that start with b and end with b", "ab",
     lambda w: a(w) % 2 == 1 and w.startswith("b") and w.endswith("b")),
    ("strings over a,b of length 15 to 20", "ab", lambda w: 15 <= len(w) <= 20),
]


@pytest.mark.parametrize("prompt,alphabet,predicate", WORDING, ids=[c[0] for c in WORDING])
def test_wording(prompt, alphabet, predicate):
    check(prompt, alphabet, predicate, {1: 30, 2: 9, 3: 6}[len(alphabet)] if "15 to 20" not in prompt else 0)
    if "15 to 20" in prompt:
        _, dfa = build(prompt)
        assert [n for n in range(30) if dfa.accepts("a" * n)] == list(range(15, 21))


@pytest.mark.parametrize("prompt", [
    # no DFA counts without a limit
    "strings where the number of a is more than the number of b plus the number of c",
    "strings where the number of a plus the number of b equals the number of c",
    "strings where the number of a mod 3 is equal to the number of b",
    "strings where the number of a plus the number of b is less than the number of a mod 3",
    # outside what is built, or unclear
    "strings where the number of a plus the number of b is 4",
    "strings where the difference between the number of a and the number of b is 1",
    "strings where the number of a plus the number of a is odd",
    "strings where the number of a times the number of a is odd",
    "strings where the number of a times the number of b is divisible by 3",
    "strings where the number of a mod 0 is less than the number of b mod 3",
    "strings of a whose length is 2i",
    "strings of a whose length is 2i+5i",
    "strings over {a,b} whose length is 2i+5k",
    "strings of length 20 to 15",
    "does not contain 00 or start with 1",
    "starts with 1 or does not contain 00 or 11",
    "does not contain 00 or 11 or end with 1",
    "a and b alternate over {a,b,c}",
    "every b has a b just before it",
])
def test_what_cannot_be_read_one_way_is_refused(prompt):
    with pytest.raises(PromptError):
        parse_prompt(prompt)


@pytest.mark.parametrize("target", [
    "", "a*1%3", "a*1%3|=", "a*1%0|=|0", "a*1%3|~|0", "a*1%3|=|b*1", "a*x%3|=|0", "c*1%3|=|0",
    "a*1%500|=|0", "a*1%100|=|b*1%100",
])
def test_a_broken_comparison_sent_directly_is_refused(target):
    spec = LogicSpec(logic_type="COUNT_COMPARE", target=target, alphabet=["a", "b"])
    with pytest.raises(ValueError):
        ArchitectAgent(model_name="test").design(spec)


def test_the_validator_catches_a_wrong_machine():
    spec = parse_prompt("strings where the number of a mod 3 is less than the number of b mod 3")
    everything = DFA(states=["q0"], alphabet=["a", "b"], start_state="q0", accept_states=["q0"],
                     transitions={"q0": {"a": "q0", "b": "q0"}})
    assert not validator.validate(everything, spec)[0]


@pytest.mark.parametrize("prompt,predicate", [
    (COUNTING[0][0], COUNTING[0][2]),
    (COUNTING[4][0], COUNTING[4][2]),
    (COUNTING[8][0], COUNTING[8][2]),
])
def test_a_comparison_is_explained(prompt, predicate):
    check_explanation(parse_prompt(prompt), predicate)


@pytest.mark.parametrize("prompt,sentence", [
    ("strings where the number of a mod 3 is not equal to the number of b mod 2",
     'Strings over {a, b} that have (number of "a"s mod 3) \u2260 (number of "b"s mod 2).'),
    ("strings where the number of a plus twice the number of b, mod 3, is less than 2",
     'Strings over {a, b} that have (number of "a"s + 2 \u00d7 number of "b"s) mod 3 < 2.'),
    ("strings over a,b that do not contain aa or bb",
     'Strings over {a, b} that do not contain "aa" and do not contain "bb".'),
])
def test_the_language_sentence_states_the_reading(prompt, sentence):
    assert describe(parse_prompt(prompt)) == sentence
