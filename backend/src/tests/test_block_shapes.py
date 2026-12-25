"""
Languages described as blocks in order: "one or more a followed by any number of b".

The sentences are the ones the past paper test could not build. Expected languages
are regular expressions run by Python, which shares nothing with the app.
"""
import re

import pytest

from core.architect import ArchitectAgent
from core.limits import PromptError
from core.models import DFA, LogicSpec
from core.prompt_parser import parse_prompt
from core.teaching.meanings import tracker_for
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


def full(pattern, also=lambda w: True):
    return lambda w: re.fullmatch(pattern, w) is not None and also(w)


SHAPES = [
    ("strings that are aba followed by any number of b, or ab followed by any number of a", "ab", full("abab*|aba*")),
    ("the string a, or one or more b", "ab", full("a|b+")),
    ("any number of x, or one or more y followed by one x", "xy", full("x*|y+x")),
    ("any number of a followed by any number of b followed by any number of c", "abc", full("a*b*c*")),
    ("one or more a followed by one or more b followed by one or more c", "abc", full("a+b+c+")),
    ("one or more a, or any number of b followed by any number of a", "ab", full("a+|b*a*")),
    ("strings over 1,2,3 where the digits are in non-decreasing order", "123", full("1*2*3*")),
    ("one or more b, then an a, then one or more b", "ab", full("b+ab+")),
    ("any number of a followed by any number of b, with total length at least 2", "ab",
     full("a*b*", lambda w: len(w) >= 2)),
    ("any number of a followed by one or more b", "ab", full("a*b+")),
    ("a's followed by b's where the total length is odd", "ab", full("a*b*", lambda w: len(w) % 2 == 1)),
    ("at least four a followed by at most three b", "ab", full("a{4,}b{0,3}")),
    ("a's followed by b's where the total length is even", "ab", full("a*b*", lambda w: len(w) % 2 == 0)),
    ("any number of 1 followed by any number of 2 followed by any number of 3", "123", full("1*2*3*")),
    ("at least two a followed by at least three b", "ab", full("a{2,}b{3,}")),
    ("strings over a,b of length at least 2 where all a come before all b", "ab",
     full("a*b*", lambda w: len(w) >= 2)),
    ("at least three a followed by an even number of b", "ab", full("a{3,}(bb)*")),
    # the same ways of saying it
    ("zeros followed by ones", "01", full("0*1*")),
    ("design a DFA that accepts strings of the form zero or more 0s followed by 1 or more 1s", "01", full("0*1+")),
    ("strings over {a,b} consisting of an odd number of a followed by exactly 2 b", "ab", full("a(aa)*bb")),
    ("any number of ab followed by c", "abc", full("(ab)*c")),
    ("2 or more a followed by 2 or fewer b", "ab", full("aa+b{0,2}")),
    # a symbol that no block uses is still in the alphabet, and never accepted
    ("strings over {a,b,c} that are any number of a followed by any number of b", "abc", full("a*b*")),
]


@pytest.mark.parametrize("prompt,alphabet,predicate", SHAPES, ids=[s[0] for s in SHAPES])
def test_blocks_in_order(prompt, alphabet, predicate):
    _, dfa = build(prompt)
    assert sorted(dfa.alphabet) == sorted(alphabet)
    for word in words(sorted(alphabet), 9 if len(alphabet) < 3 else 7):
        assert dfa.accepts(word) == predicate(word), f"wrong answer on {word!r}"


@pytest.mark.parametrize("prompt", [
    "one or more b",                                                      # may mean "contains"
    "any number of a followed by any number of b or c",                   # where does "or" reach?
    "any number of a followed by one or more b or one or more c",
    "strings with at least two a followed by at least three b",           # contains, or is made of?
    "one or more a followed by some b",
    "strings that are not any number of a followed by any number of b",
    "any number of a followed by b, or b followed by any number of a with even length",
    "any number of a followed by any number of b with a followed by c",
])
def test_an_unclear_shape_is_refused(prompt):
    with pytest.raises(PromptError):
        parse_prompt(prompt)


@pytest.mark.parametrize("prompt", ["a followed by b", "every a is followed by b", "strings with 0 followed by 1"])
def test_other_uses_of_followed_by_are_left_alone(prompt):
    try:
        spec = parse_prompt(prompt)
    except PromptError:
        return
    assert "BLOCKS" not in spec.model_dump_json()


@pytest.mark.parametrize("prompt", [
    "at least 100 a followed by at least 100 b followed by at least 100 c",
    "any number of a followed by any number of b followed by at least 101 c",
])
def test_too_large_a_shape_is_refused(prompt):
    with pytest.raises(PromptError):
        build(prompt)


@pytest.mark.parametrize("target", ["", "a", "a:1:0:1", "a:0::0", "a:x::1", ":0::1", "a:0::1," * 20 + "a:0::1"])
def test_a_broken_spec_sent_directly_is_refused(target):
    spec = LogicSpec(logic_type="BLOCKS", target=target, alphabet=["a", "b"])
    with pytest.raises(PromptError):
        ArchitectAgent(model_name="test").design(spec)


def test_the_validator_catches_a_wrong_machine():
    spec = parse_prompt("any number of a followed by one or more b")
    everything = DFA(states=["q0"], alphabet=["a", "b"], start_state="q0", accept_states=["q0"],
                     transitions={"q0": {"a": "q0", "b": "q0"}})
    assert not validator.validate(everything, spec)[0]


@pytest.mark.parametrize("prompt,predicate", [
    ("one or more a followed by an even number of b", full("a+(bb)*")),
    ("strings that are aba followed by any number of b, or ab followed by any number of a", full("abab*|aba*")),
    ("any number of a followed by any number of b, with total length at least 2", full("a*b*", lambda w: len(w) >= 2)),
])
def test_a_shape_is_explained(prompt, predicate):
    check_explanation(parse_prompt(prompt), predicate)


def test_the_language_sentence():
    text = parse_and_describe("any number of a followed by one or more b")
    assert text == 'Strings over {a, b} that are made of any number of "a"s, then one or more "b"s.'


def parse_and_describe(prompt):
    from core.teaching.meanings import describe
    return describe(parse_prompt(prompt))


@pytest.mark.parametrize("target,read,sentence", [
    ("a:1:1:1", "a", 'This is "a".'),
    ("b:0:3:1", "bbb", 'This is at most 3 "b"s.'),
    ("a:2:2:1,b:1::1", "aa", 'This can still become exactly 2 "a"s, then one or more "b"s: '
                             'in the block of one or more "b"s, none read so far.'),
])
def test_a_finished_block_is_not_offered_again(target, read, sentence):
    tracker = tracker_for(LogicSpec(logic_type="BLOCKS", target=target, alphabet=["a", "b"]), ["a", "b"])
    state = tracker.start
    for symbol in read:
        state = tracker.step(state, symbol)
    assert tracker.facts(state) == (sentence,)
