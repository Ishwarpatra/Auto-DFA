"""
Every operation on DFAs, on random machines, against reference.py (roadmap R2).

All randomness comes from fixed seeds, so a failure repeats; its seed is in the
message. The machines are small, partial as often as not, and their state names
collide on purpose with the ones the code under test invents.
"""
import copy
import random

import pytest

import reference
from core.grammar import GrammarBuilder
from core.models import DFA
from core.optimizer import DFAOptimizer
from core.product import ProductConstructionEngine

engine = ProductConstructionEngine()
optimizer = DFAOptimizer(verbose=False)
CASES = 600


def dfas(seed_base, count=CASES, **options):
    """(seed, random DFA, its untouched copy)"""
    for i in range(count):
        seed = seed_base + i
        dfa = reference.random_dfa(random.Random(seed), DFA, **options)
        yield seed, dfa, copy.deepcopy(dfa)


def assert_well_formed(dfa, seed, complete=True):
    states = set(dfa.states)
    assert len(states) == len(dfa.states), f"seed {seed}: a state name is used twice: {dfa.states}"
    assert dfa.start_state in states, f"seed {seed}"
    assert set(dfa.accept_states) <= states, f"seed {seed}"
    assert set(dfa.transitions) <= states, f"seed {seed}"
    for state, row in dfa.transitions.items():
        assert set(row) <= set(dfa.alphabet) and set(row.values()) <= states, f"seed {seed}: row {state} {row}"
    if complete:
        missing = [(s, c) for s in dfa.states for c in dfa.alphabet if c not in dfa.transitions.get(s, {})]
        assert missing == [], f"seed {seed}: transitions missing"


def assert_unchanged(dfa, before, seed):
    assert dfa.model_dump() == before.model_dump(), f"seed {seed}: the input was modified"


def test_the_reference_check_finds_a_planted_difference():
    """A check that cannot fail would make every test below pass."""
    even = DFA(states=["e", "o"], alphabet=["0", "1"], start_state="e", accept_states=["e"],
               transitions={"e": {"0": "e", "1": "o"}, "o": {"0": "o", "1": "e"}})
    nearly = DFA(states=["e", "o"], alphabet=["0", "1"], start_state="e", accept_states=["e"],
                 transitions={"e": {"0": "e", "1": "o"}, "o": {"0": "o"}})
    assert reference.counterexample(even, [even]) is None
    assert reference.counterexample(nearly, [even]) == "11"
    assert reference.minimal_size(even) == 2
    assert reference.minimal_size(nearly) == 2  # "o" can no longer accept: it is the reject state


def test_accepts_and_the_trace_agree_with_a_plain_simulation():
    for seed, dfa, _ in dfas(10_000):
        for word in reference.words(dfa.alphabet, 4):
            expected = reference.run(dfa, word)
            assert dfa.accepts(word) is expected, f"seed {seed}: {word!r}"
            assert dfa.simulate_with_trace(word)["accepted"] is expected, f"seed {seed}: {word!r}"
        assert dfa.accepts("?") is False
        assert dfa.simulate_with_trace("?")["accepted"] is False


def test_completing_keeps_the_language():
    for seed, dfa, before in dfas(20_000):
        complete = engine.complete_dfa(dfa)
        assert_well_formed(complete, seed)
        assert set(dfa.states) <= set(complete.states), f"seed {seed}: a state was lost"
        assert reference.counterexample(complete, [before]) is None, f"seed {seed}"
        assert_unchanged(dfa, before, seed)


def test_inverting_accepts_exactly_the_other_strings():
    for seed, dfa, before in dfas(30_000):
        inverted = engine.invert(dfa)
        assert_well_formed(inverted, seed)
        word = reference.counterexample(inverted, [before], lambda accepted: not accepted[0])
        assert word is None, f"seed {seed}: wrong on {word!r}"
        assert_unchanged(dfa, before, seed)


def test_minimizing_keeps_the_language_and_gives_the_fewest_states():
    for seed, dfa, before in dfas(40_000, max_states=8):
        smallest = engine.minimize(dfa)
        assert_well_formed(smallest, seed)
        word = reference.counterexample(smallest, [before])
        assert word is None, f"seed {seed}: wrong on {word!r}"
        assert len(smallest.states) == reference.minimal_size(before), f"seed {seed}: {smallest.states}"
        assert_unchanged(dfa, before, seed)


@pytest.mark.parametrize("operation,combine", [("AND", all), ("OR", any)])
def test_combining_two_machines(operation, combine):
    for i in range(CASES):
        rng = random.Random(50_000 + i)
        alphabet = rng.choice([["0", "1"], ["a", "b", "c"]])
        first = reference.random_dfa(rng, DFA, alphabet=alphabet)
        second = reference.random_dfa(rng, DFA, alphabet=alphabet)
        product = engine.combine(first, second, operation)
        assert_well_formed(product, 50_000 + i)
        word = reference.counterexample(product, [first, second], combine)
        assert word is None, f"seed {50_000 + i}: wrong on {word!r}"
        assert len(product.states) == reference.minimal_size(product), f"seed {50_000 + i}: not minimal"


def test_combining_different_alphabets_is_refused():
    one = DFA(states=["q"], alphabet=["a"], transitions={}, start_state="q", accept_states=[])
    two = DFA(states=["q"], alphabet=["b"], transitions={}, start_state="q", accept_states=[])
    with pytest.raises(ValueError, match="Alphabet Mismatch"):
        engine.combine(one, two, "AND")


@pytest.mark.parametrize("keep_completeness", [True, False])
def test_cleanup_keeps_the_language(keep_completeness):
    for seed, dfa, before in dfas(60_000):
        cleaned = optimizer.cleanup(dfa, keep_completeness=keep_completeness)
        assert_well_formed(cleaned, seed, complete=keep_completeness)
        word = reference.counterexample(cleaned, [before])
        assert word is None, f"seed {seed}: wrong on {word!r}"
        assert_unchanged(dfa, before, seed)


def test_useful_states_are_the_reachable_ones_that_can_still_accept():
    for seed, dfa, _ in dfas(70_000):
        def reachable_from(start):
            found = [start]
            for state in found:
                found += [n for n in dfa.transitions.get(state, {}).values() if n not in found]
            return set(found)

        expected = {s for s in reachable_from(dfa.start_state) if reachable_from(s) & set(dfa.accept_states)}
        assert optimizer.find_useful_states(dfa) == expected, f"seed {seed}"


def test_the_grammar_generates_exactly_the_language():
    def generates(grammar, word):
        variables = {"S"}
        for symbol in word:
            variables = {p[1:] for v in variables for p in grammar[v] if p and p[0] == symbol}
        return any("" in grammar[v] for v in variables)

    for seed, dfa, before in dfas(80_000, count=300):
        grammar = GrammarBuilder.build_from_dfa(dfa)
        assert len(grammar) == len(dfa.states), f"seed {seed}: two states share a variable"
        for word in reference.words(dfa.alphabet, 5):
            assert generates(grammar, word) == reference.run(before, word), f"seed {seed}: {word!r}"


def test_grammar_variables_stay_apart_beyond_the_alphabet():
    states = [f"q{i:02d}" for i in range(40)]
    counter = DFA(states=states, alphabet=["1"], start_state="q00", accept_states=["q39"],
                  transitions={s: {"1": states[(i + 1) % 40]} for i, s in enumerate(states)})
    grammar = GrammarBuilder.build_from_dfa(counter)
    assert len(grammar) == 40
    assert sum("" in productions for productions in grammar.values()) == 1
