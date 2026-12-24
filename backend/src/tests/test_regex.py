"""Regular expression to NFA (Thompson's construction), checked against Python's re."""
import random
import re

import pytest

from core.machines import MachineError, regex_to_nfa
from tests.reference import words


def as_python(read_as):
    """
    read_as uses | * ( ), so only the empty string and the empty set need translating,
    and a repeated star, which re refuses although it means the same as one.
    """
    return re.sub(r"\*+", "*", read_as).replace("\u03b5", "(?:)").replace("\u2205", "(?!)")


def random_expression(rng, depth):
    """(textbook spelling, Python spelling) of one random expression."""
    if depth == 0 or rng.random() < 0.3:
        return rng.choice([("a", "a"), ("b", "b"), ("a", "a"), ("b", "b"), ("\u03b5", "(?:)"), ("\u2205", "(?!)")])
    rule = rng.choice(["union", "concat", "star"])
    first, python_first = random_expression(rng, depth - 1)
    if rule == "star":
        return f"({first})*", f"(?:{python_first})*"
    second, python_second = random_expression(rng, depth - 1)
    if rule == "union":
        return f"({first}){rng.choice('+|')}({second})", f"(?:{python_first}|{python_second})"
    return f"({first})({second})", f"(?:{python_first}{python_second})"


@pytest.mark.parametrize("first", range(0, 2000, 500))
def test_random_expressions_agree_with_python_re_up_to_length_7(first):
    for seed in range(first, first + 125):
        ours, python = random_expression(random.Random(seed), 3)
        result = regex_to_nfa(ours)
        for word in words("ab", 7):
            expected = re.fullmatch(python, word) is not None
            assert result["nfa"].accepts(word) is expected, f"seed {seed}: {ours} on {word!r}"
            shown = re.fullmatch(as_python(result["read_as"]), word) is not None
            assert shown is expected, f"seed {seed}: {ours} was shown as {result['read_as']}"


@pytest.mark.parametrize("text, read_as, accepted, rejected", [
    ("(a+b)*abb", "(a|b)*abb", ["abb", "aabb", "babb"], ["", "ab", "abba"]),
    ("a+bc*", "a|bc*", ["a", "b", "bccc"], ["ac", "abc"]),
    ("(a + b) c", "(a|b)c", ["ac", "bc"], ["a", "c"]),
    ("ab*", "ab*", ["a", "abbb"], ["abab"]),
    ("(ab)**", "(ab)**", ["", "abab"], ["aba"]),
    ("0(0|1)*1", "0(0|1)*1", ["01", "0001"], ["0", "10"]),
    ("\u03bb|a", "\u03b5|a", ["", "a"], ["aa"]),
    ("a\u2205|b", "a\u2205|b", ["b"], ["a", ""]),
])
def test_how_an_expression_is_read(text, read_as, accepted, rejected):
    result = regex_to_nfa(text)
    assert result["read_as"] == read_as
    assert all(result["nfa"].accepts(word) for word in accepted)
    assert not any(result["nfa"].accepts(word) for word in rejected)


def test_the_steps_build_the_whole_nfa():
    result = regex_to_nfa("a|b")
    assert result["steps"][0] == {"part": "a", "rule": "symbol", "start": "q0", "accept": "q1",
                                  "added": [["q0", "a", "q1"]]}
    assert [step["rule"] for step in result["steps"]] == ["symbol", "symbol", "union"]
    nfa = result["nfa"]
    assert (nfa.start_state, nfa.accept_states, nfa.alphabet) == ("q4", ["q5"], ["a", "b"])
    arrows = [[s, a, t] for s, row in nfa.transitions.items() for a, targets in row.items() for t in targets]
    assert sorted(arrows) == sorted(edge for step in result["steps"] for edge in step["added"])
    assert result["checked"] == {"max_length": 6, "words": 127}


@pytest.mark.parametrize("text, message", [
    ("", "empty"),
    ("   ", "empty"),
    ("a+", "end"),       # "+" is "or", never "one or more"
    ("a+*", "'\\*'"),
    ("+a", "'\\+'"),
    ("*a", "'\\*'"),
    ("()", "'\\)'"),
    ("(a", "\\)"),
    ("a)", "'\\)'"),
    ("a?", "'\\?'"),
    ("a.b", "'\\.'"),
    ("[ab]", "'\\['"),
    ("a" * 101, "100"),
    ("a" * 61, "more than 120 states"),
    ("abcdefghijklmnopqrstuvwxyzABCDEFGHIJK", "36 symbols"),
])
def test_an_expression_that_cannot_be_read_is_refused(text, message):
    with pytest.raises(MachineError, match=message):
        regex_to_nfa(text)


def test_deep_nesting_is_handled():
    assert regex_to_nfa("(" * 49 + "a" + ")" * 49)["read_as"] == "a"
    assert regex_to_nfa("a" + "*" * 14)["nfa"].accepts("aaaa")


@pytest.mark.parametrize("text", [
    "(0+1+2+3+4+5+6+7+8+9)*",
    "(a+b)(a+b)(a+b)(a+b)(a+b)(a+b)",
    "(00+11+(01+10)(00+11)*(01+10))*",     # an even number of 0s and of 1s
])
def test_ordinary_textbook_expressions_fit(text):
    assert regex_to_nfa(text)["checked"]["words"] > 0
