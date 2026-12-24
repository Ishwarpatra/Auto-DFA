"""find_difference: exact comparison of two DFAs, checked against brute force."""
import random

import pytest

from core.models import DFA
from core.teaching import compare
from core.teaching.compare import Difference, find_difference
from tests.reference import counterexample, run, words


def dfa(transitions, accept, alphabet=("0", "1"), start="q0"):
    return DFA(states=list(transitions), alphabet=list(alphabet), transitions=transitions,
               start_state=start, accept_states=list(accept))


def random_dfa(rng, partial):
    states = [f"q{i}" for i in range(rng.randint(1, 3))]
    transitions = {
        s: {a: rng.choice(states) for a in "01" if not partial or rng.random() < 0.8}
        for s in states
    }
    return dfa(transitions, [s for s in states if rng.random() < 0.5])


ENDS_WITH_1 = dfa({"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0", "1": "q1"}}, ["q1"])


@pytest.mark.parametrize("seed", range(10))
def test_agrees_with_brute_force_on_random_pairs(seed):
    rng = random.Random(seed)
    for _ in range(150):
        first, second = random_dfa(rng, seed % 2), random_dfa(rng, seed % 3 == 0)
        found = find_difference(first, second)
        brute = next((w for w in words("01", 8) if run(first, w) != run(second, w)), None)
        if brute is not None:
            assert found == Difference(brute, run(first, brute))
        elif found is not None:
            assert len(found.word) > 8 and run(first, found.word) != run(second, found.word)
        # an independent exact walk (tests/reference.py) agrees on equivalence
        assert (found is None) == (counterexample(first, [second]) is None)


def test_equal_languages_of_different_shape():
    doubled = dfa({"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0", "1": "q2"},
                   "q2": {"0": "q0", "1": "q1"}}, ["q1", "q2"])
    assert find_difference(ENDS_WITH_1, doubled) is None


def test_a_difference_on_the_empty_string_is_not_mistaken_for_none():
    everything = dfa({"q0": {"0": "q0", "1": "q0"}}, ["q0"])
    found = find_difference(ENDS_WITH_1, everything)
    assert found == Difference("", False)
    assert found  # truthy although the word is ""


def test_a_difference_only_at_a_great_length_is_found():
    def length_multiple_of(k):
        return dfa({f"q{i}": {"0": f"q{(i + 1) % k}", "1": f"q{(i + 1) % k}"} for i in range(k)}, ["q0"])

    found = find_difference(length_multiple_of(97), length_multiple_of(1))
    assert found == Difference("0", False)
    nearly = dfa({f"q{i}": {"0": f"q{min(i + 1, 40)}", "1": f"q{min(i + 1, 40)}"} for i in range(41)},
                 [f"q{i}" for i in range(40)])
    everything = dfa({"q0": {"0": "q0", "1": "q0"}}, ["q0"])
    assert find_difference(everything, nearly) == Difference("0" * 40, True)


def test_missing_arrows_reject():
    partial = dfa({"q0": {"1": "q1"}, "q1": {}}, ["q1"])
    exactly_one = dfa({"q0": {"0": "t", "1": "q1"}, "q1": {"0": "t", "1": "t"}, "t": {"0": "t", "1": "t"}}, ["q1"])
    assert find_difference(partial, exactly_one) is None


@pytest.mark.parametrize("other", [
    dfa({"q0": {"a": "q0", "b": "q0"}}, [], alphabet="ab"),
    dfa({"q0": {"0": "q9", "1": "q0"}}, []),
    dfa({"q0": {"0": "q0", "1": "q0", "2": "q0"}}, []),
    dfa({"q0": {"0": "q0", "1": "q0"}}, ["q9"]),
])
def test_machines_that_cannot_be_compared_raise(other):
    with pytest.raises(ValueError):
        find_difference(ENDS_WITH_1, other)


def test_symbols_must_be_single_characters():
    long_symbol = dfa({"q0": {"ab": "q0"}}, [], alphabet=["ab"])
    with pytest.raises(ValueError):
        find_difference(long_symbol, long_symbol)


def test_too_large_to_compare_raises_and_never_says_equal(monkeypatch):
    monkeypatch.setattr(compare, "MAX_PAIRS", 1)
    with pytest.raises(compare.TooLarge):
        find_difference(ENDS_WITH_1, ENDS_WITH_1)
