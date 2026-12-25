"""
Conditions on places in the string, and the odd cases of the past paper test.

Each sentence is checked against a yes/no rule written in plain Python, which
shares nothing with the app.
"""
import pytest

from core.architect import ArchitectAgent
from core.limits import PromptError
from core.models import DFA, LogicSpec
from core.prompt_parser import parse_prompt
from core.teaching.meanings import describe
from tests.test_counting_and_wording import build, check, validator
from tests.test_teaching_explain import check_explanation


def within(pattern, before, after):
    def rule(w):
        return any(w.startswith(pattern, i) and i >= before and len(w) - i - len(pattern) <= after
                   for i in range(len(w)))
    return rule


SENTENCES = [
    ("binary strings with 0 as the second symbol and 1 as the fourth symbol from the end", "01",
     lambda w: len(w) >= 4 and w[1] == "0" and w[-4] == "1"),
    ("strings over a,b of length at least 4 with b as the second symbol and a as the fourth symbol", "ab",
     lambda w: len(w) >= 4 and w[1] == "b" and w[3] == "a"),
    ("strings over a,b that contain abb with at least 3 symbols before it and at most 2 symbols after it", "ab",
     within("abb", 3, 2)),
    ("binary strings with a 1 that has at least two symbols before it and at most two after it", "01",
     within("1", 2, 2)),
    ("strings over a,b of length at least 6 whose first two symbols equal the last two", "ab",
     lambda w: len(w) >= 6 and w[:2] == w[-2:]),
    ("strings over a,b whose first two symbols are the same as the last two", "ab",
     lambda w: len(w) >= 2 and w[:2] == w[-2:]),
    # "block" means two copies that do not share symbols
    ("binary strings that begin and end with the same block of one or two symbols", "01",
     lambda w: any(len(w) >= 2 * k and w[:k] == w[-k:] for k in (1, 2))),
    ("all binary strings except 11 and 111", "01", lambda w: w not in ("11", "111")),
    ("all strings except the string 111", "01", lambda w: w != "111"),
    ("any string except the strings ab, ba and abab", "ab", lambda w: w not in ("ab", "ba", "abab")),
    ("no strings over a,b,c are accepted", "abc", lambda w: False),
    ("design a DFA over {a,b} that accepts no strings", "ab", lambda w: False),
    ("binary strings of length at least 4 that start with 000 and end with 1, or start with 111 and end with 0", "01",
     lambda w: len(w) >= 4 and (w.startswith("000") and w.endswith("1") or w.startswith("111") and w.endswith("0"))),
    ("strings of a's whose length is divisible by 3 or by 5", "a", lambda w: len(w) % 3 == 0 or len(w) % 5 == 0),
]


@pytest.mark.parametrize("prompt,alphabet,predicate", SENTENCES, ids=[s[0] for s in SENTENCES])
def test_sentence(prompt, alphabet, predicate):
    check(prompt, alphabet, predicate, {1: 30, 2: 10, 3: 6}[len(alphabet)])


@pytest.mark.parametrize("prompt", [
    "strings whose first two symbols equal the last three",
    "strings whose first 20 symbols equal the last 20",
    "strings that begin and end with the same block of 20 symbols",
    "strings containing abb with at least 100 symbols before it and at most 100 after it",
    "strings with 0 as the second symbol and 1",
    "no strings are accepted",                          # no alphabet to draw the machine over
    "strings except those that contain 11",
    "all strings except 111",
    "strings of length 4 that start with 0 and end with 1, or start with 1 and end with 0",
    "binary strings of length at least 4 that start with 0 and end with 1, or end with 0",
])
def test_what_cannot_be_read_is_refused(prompt):
    with pytest.raises(PromptError):
        build(prompt)


def test_the_exams_empty_language_is_drawn_when_the_length_is_named_twice():
    check("binary strings whose length is divisible by 4 and length is not divisible by 2", "01", lambda w: False, 10)
    check_explanation(parse_prompt("length is divisible by 6 and length is not divisible by 3"), lambda w: False)


@pytest.mark.parametrize("prompt", [
    # the second "divisible" could be the binary value, so the app asks
    "binary strings whose length is divisible by 4 and not divisible by 2",
    "length is divisible by 3 and length is divisible by 4 and length is not divisible by 5 and length is 7",
])
def test_an_unclear_or_contradictory_length_is_still_refused(prompt):
    with pytest.raises(PromptError):
        parse_prompt(prompt)


@pytest.mark.parametrize("logic_type,target", [
    ("SAME_AFFIXES", ""), ("SAME_AFFIXES", "0:0"), ("SAME_AFFIXES", "50:50"), ("SAME_AFFIXES", "2"),
    ("SAME_AFFIXES", "2:1"),
    ("OCCURS_WITHIN", "ab"), ("OCCURS_WITHIN", ":1:1"), ("OCCURS_WITHIN", "ab:x:1"), ("OCCURS_WITHIN", "ab:1:-1"),
    ("OCCURS_WITHIN", "c:1:1"), ("OCCURS_WITHIN", "ab:100:100"),
])
def test_a_broken_condition_sent_directly_is_refused(logic_type, target):
    spec = LogicSpec(logic_type=logic_type, target=target, alphabet=["a", "b"])
    with pytest.raises(ValueError):
        ArchitectAgent(model_name="test").design(spec)


@pytest.mark.parametrize("logic_type,target", [("SAME_AFFIXES", "2:2"), ("OCCURS_WITHIN", "ab:1:1")])
def test_the_validator_catches_a_wrong_machine(logic_type, target):
    spec = LogicSpec(logic_type=logic_type, target=target, alphabet=["a", "b"])
    everything = DFA(states=["q0"], alphabet=["a", "b"], start_state="q0", accept_states=["q0"],
                     transitions={"q0": {"a": "q0", "b": "q0"}})
    assert not validator.validate(everything, spec)[0]


@pytest.mark.parametrize("index", [2, 3, 4, 7, 10])
def test_the_machine_is_explained(index):
    prompt, _, predicate = SENTENCES[index]
    check_explanation(parse_prompt(prompt), predicate)


@pytest.mark.parametrize("prompt,sentence", [
    ("no strings over a,b,c are accepted", "The empty language over {a, b, c}: no string is accepted."),
    ("all strings except the string 111", 'Strings of 0s and 1s that are not exactly "111".'),
    ("strings over a,b that contain abb with at least 3 symbols before it and at most 2 symbols after it",
     'Strings over {a, b} that contain "abb" with at least 3 symbols before it and at most 2 symbols after it.'),
    ("strings over a,b whose first two symbols equal the last two",
     "Strings over {a, b} that start with the same 2 symbols they end with."),
])
def test_the_language_sentence(prompt, sentence):
    assert describe(parse_prompt(prompt)) == sentence
