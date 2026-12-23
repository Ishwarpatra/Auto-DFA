"""
Random condition trees through the builders and the validator (roadmap R2).

Each tree comes with its own predicate, written here from the meaning of the
condition names. The built DFA is compared with that predicate on every short
string and on seeded random long ones, and the validator's verdict on damaged
copies of it is compared with an exact equivalence check.
"""
import random
from unittest.mock import patch

import pytest

import reference
from core.agents import ArchitectAgent
from core.limits import PromptError
from core.models import DFA, LogicSpec
from core.validator import DeterministicValidator

validator = DeterministicValidator()


@pytest.fixture(scope="module")
def architect():
    """An architect that never reads or writes the on-disk cache."""
    with patch("diskcache.Cache") as cache_class:
        cache_class.return_value.get.return_value = None
        yield ArchitectAgent(model_name="test")


def value(word, alphabet):
    """The string as a number; the i-th symbol of the sorted alphabet is the digit i."""
    number = 0
    for symbol in word:
        number = number * len(alphabet) + sorted(alphabet).index(symbol)
    return number


def pattern(rng, alphabet):
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 3)))


def random_condition(rng, alphabet):
    """(logic_type, target, predicate)"""
    p = pattern(rng, alphabet)
    c = rng.choice(alphabet)
    n = rng.randint(0, 4)
    k = rng.randint(1, 5)
    r = rng.randrange(k)
    choices = [
        ("STARTS_WITH", p, lambda s: s.startswith(p)),
        ("NOT_STARTS_WITH", p, lambda s: not s.startswith(p)),
        ("ENDS_WITH", p, lambda s: s.endswith(p)),
        ("NOT_ENDS_WITH", p, lambda s: not s.endswith(p)),
        ("CONTAINS", p, lambda s: p in s),
        ("NOT_CONTAINS", p, lambda s: p not in s),
        ("NO_CONSECUTIVE", p, lambda s: p + p not in s),
        ("EXACT_LENGTH", str(n), lambda s: len(s) == n),
        ("MIN_LENGTH", str(n), lambda s: len(s) >= n),
        ("MAX_LENGTH", str(n), lambda s: len(s) <= n),
        ("LENGTH_MOD", f"{r}:{k}", lambda s: len(s) % k == r),
        ("COUNT_MOD", f"{c}:{r}:{k}", lambda s: s.count(c) % k == r),
        ("EVEN_COUNT", c, lambda s: s.count(c) % 2 == 0),
        ("ODD_COUNT", c, lambda s: s.count(c) % 2 == 1),
        ("MIN_COUNT", f"{c}:{n}", lambda s: s.count(c) >= n),
        ("MAX_COUNT", f"{c}:{n}", lambda s: s.count(c) <= n),
    ]
    if alphabet in (["0", "1"], ["0", "1", "2"]):
        choices += [
            ("DIVISIBLE_BY", str(k), lambda s: value(s, alphabet) % k == 0),
            ("NOT_DIVISIBLE_BY", str(k), lambda s: value(s, alphabet) % k != 0),
        ]
    if alphabet == ["0", "1"]:
        choices += [
            ("PRODUCT_EVEN", None, lambda s: "0" in s),
            ("PRODUCT_ODD", None, lambda s: "0" not in s),
        ]
    return rng.choice(choices)


def random_tree(rng, alphabet, depth=2):
    """(LogicSpec, predicate)"""
    kind = rng.choice(["AND", "OR", "NOT", "atom", "atom"]) if depth else "atom"
    if kind == "atom":
        logic_type, target, predicate = random_condition(rng, alphabet)
        return LogicSpec(logic_type=logic_type, target=target, alphabet=list(alphabet)), predicate
    if kind == "NOT":
        child, predicate = random_tree(rng, alphabet, depth - 1)
        return (LogicSpec(logic_type="NOT", alphabet=list(alphabet), children=[child]),
                lambda s: not predicate(s))
    parts = [random_tree(rng, alphabet, depth - 1) for _ in range(rng.randint(2, 3))]
    join = all if kind == "AND" else any
    return (LogicSpec(logic_type=kind, alphabet=list(alphabet), children=[spec for spec, _ in parts]),
            lambda s: join(predicate(s) for _, predicate in parts))


ALPHABETS = [["0", "1"], ["0", "1"], ["a", "b"], ["a", "b", "c"], ["0", "1", "2"]]
CASES_PER_BATCH = 100


@pytest.mark.parametrize("batch", range(4))
def test_random_condition_trees(architect, batch):
    built = 0
    for i in range(CASES_PER_BATCH):
        seed = 1000 * batch + i
        rng = random.Random(seed)
        alphabet = rng.choice(ALPHABETS)
        spec, predicate = random_tree(rng, alphabet)
        try:
            dfa = architect.design(spec)
        except PromptError:
            continue  # over a size limit: refused, not answered wrongly
        built += 1
        shown = f"seed {seed}: {spec.model_dump_json(exclude_defaults=True)}"
        assert sorted(dfa.alphabet) == alphabet, shown

        longest = 7 if len(alphabet) == 2 else 5
        for word in [*reference.words(alphabet, longest), *reference.long_words(alphabet, 150, 40, seed)]:
            assert reference.run(dfa, word) == predicate(word), f"{shown}: wrong on {word!r}"
        for word in reference.long_words(alphabet, 20, 12, seed):
            assert validator.get_truth(word, spec) == predicate(word), f"{shown}: get_truth on {word!r}"
        assert validator.validate(dfa, spec) == (True, "Passed"), shown
        assert_validator_judges_damage_correctly(rng, dfa, spec, shown)
    assert built >= CASES_PER_BATCH * 0.9, "too few trees were built for this to test anything"


def assert_validator_judges_damage_correctly(rng, dfa, spec, shown):
    """
    `dfa` has just been compared with the reference, so a damaged copy is valid
    exactly when it still accepts the same strings.
    """
    for _ in range(3):
        transitions = {s: dict(row) for s, row in dfa.transitions.items()}
        accept = set(dfa.accept_states)
        state, symbol = rng.choice(dfa.states), rng.choice(dfa.alphabet)
        damage = rng.choice(["flip", "redirect", "remove"])
        if damage == "flip":
            accept ^= {state}
        elif damage == "redirect":
            transitions[state][symbol] = rng.choice(dfa.states)
        else:
            del transitions[state][symbol]
        damaged = DFA(states=dfa.states, alphabet=dfa.alphabet, transitions=transitions,
                      start_state=dfa.start_state, accept_states=sorted(accept))
        same = reference.counterexample(damaged, [dfa]) is None
        ok, message = validator.validate(damaged, spec)
        assert ok == same, f"{shown}: {damage} {state} {symbol!r}: {message}"
