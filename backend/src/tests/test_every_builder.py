"""
Every builder, with every small parameter, against a reference answer (roadmap R2).

The check covers strings of every length, not a sample. Each condition is written
here as "what must be remembered about the string so far" (start, step) and
"is what was remembered accepted". Walking the built DFA and that memory together
visits every pair they can reach, so any string they disagree on is found.
"""
from collections import deque
from unittest.mock import patch

import pytest

import reference
from core.agents import ArchitectAgent
from core.models import LogicSpec


@pytest.fixture(scope="module")
def architect():
    """An architect that never reads or writes the on-disk cache."""
    with patch("diskcache.Cache") as cache_class:
        cache_class.return_value.get.return_value = None
        yield ArchitectAgent(model_name="test")


def shortest_difference(dfa, start, step, accepts):
    """The shortest string the DFA gets wrong, or None."""
    first = (dfa.start_state, start)
    queue, seen = deque([(first, "")]), {first}
    while queue:
        (state, memory), word = queue.popleft()
        if (state in dfa.accept_states) != accepts(memory):
            return word
        for symbol in dfa.alphabet:
            pair = (dfa.transitions.get(state, {}).get(symbol), step(memory, symbol))
            if pair not in seen:
                seen.add(pair)
                queue.append((pair, word + symbol))
    return None


# ---------------------------------------------------------------------------
# The reference conditions: (start, step, accepts)
# ---------------------------------------------------------------------------

def starts_with(p):
    return "", lambda m, c: (m + c)[:len(p)], lambda m: m == p


def ends_with(p):
    return "", lambda m, c: (m + c)[-len(p):], lambda m: m.endswith(p)


def contains(p):
    def step(m, c):
        return True if m is True or (m + c).endswith(p) else (m + c)[-len(p):]

    return "", step, lambda m: m is True


def counted(symbol, cap, test):
    """test(number of `symbol`s, or of all symbols if None), exact up to `cap`."""
    return 0, lambda m, c: min(m + (symbol is None or c == symbol), cap), test


def modulo(symbol, k, test):
    return 0, lambda m, c: (m + (symbol is None or c == symbol)) % k, test


def as_number(alphabet, k, test):
    return 0, lambda m, c: (m * len(alphabet) + alphabet.index(c)) % k, test


def negated(condition):
    start, step, accepts = condition
    return start, step, lambda m: not accepts(m)


# ---------------------------------------------------------------------------
# Every parameter
# ---------------------------------------------------------------------------

BINARY, ABC = ["0", "1"], ["a", "b", "c"]
PATTERNS = [(BINARY, p) for p in reference.words(BINARY, 4) if p] + [(ABC, p) for p in reference.words(ABC, 3) if p]
NUMBERS = range(31)
MODULI = range(1, 13)
DIGITS = {base: list("0123456789abcdef"[:base]) for base in (2, 3, 10, 16)}  # the bases the builder accepts


def pattern_cases():
    for alphabet, p in PATTERNS:
        for name, condition in [("STARTS_WITH", starts_with(p)), ("ENDS_WITH", ends_with(p)), ("CONTAINS", contains(p))]:
            yield alphabet, name, p, condition
            yield alphabet, f"NOT_{name}", p, negated(condition)
        yield alphabet, "NO_CONSECUTIVE", p, negated(contains(p + p))


def length_cases():
    for alphabet in (BINARY, ABC):
        for n in NUMBERS:
            yield alphabet, "EXACT_LENGTH", str(n), counted(None, n + 1, lambda m, n=n: m == n)
            yield alphabet, "MIN_LENGTH", str(n), counted(None, n + 1, lambda m, n=n: m >= n)
            yield alphabet, "MAX_LENGTH", str(n), counted(None, n + 1, lambda m, n=n: m <= n)
        for k in MODULI:
            for r in range(k):
                yield alphabet, "LENGTH_MOD", f"{r}:{k}", modulo(None, k, lambda m, r=r: m == r)


def count_cases():
    for alphabet in (BINARY, ABC):
        for symbol in alphabet:
            yield alphabet, "EVEN_COUNT", symbol, modulo(symbol, 2, lambda m: m == 0)
            yield alphabet, "ODD_COUNT", symbol, modulo(symbol, 2, lambda m: m == 1)
            for n in NUMBERS:
                yield alphabet, "MIN_COUNT", f"{symbol}:{n}", counted(symbol, n + 1, lambda m, n=n: m >= n)
                yield alphabet, "MAX_COUNT", f"{symbol}:{n}", counted(symbol, n + 1, lambda m, n=n: m <= n)
            for k in MODULI:
                for r in range(k):
                    yield alphabet, "COUNT_MOD", f"{symbol}:{r}:{k}", modulo(symbol, k, lambda m, r=r: m == r)


def number_cases():
    for alphabet in DIGITS.values():
        for k in range(1, 41):
            zero = as_number(alphabet, k, lambda m: m == 0)
            yield alphabet, "DIVISIBLE_BY", str(k), zero
            yield alphabet, "NOT_DIVISIBLE_BY", str(k), negated(zero)
    has_a_zero = contains("0")
    yield BINARY, "EVEN_NUMBER", None, as_number(BINARY, 2, lambda m: m == 0)
    yield BINARY, "PRODUCT_EVEN", None, has_a_zero
    yield BINARY, "PRODUCT_ODD", None, negated(has_a_zero)


@pytest.mark.parametrize("cases", [pattern_cases, length_cases, count_cases, number_cases])
def test_every_small_parameter(architect, cases):
    wrong = []
    checked = 0
    for alphabet, logic_type, target, condition in cases():
        dfa = architect.design(LogicSpec(logic_type=logic_type, target=target, alphabet=list(alphabet)))
        checked += 1
        word = shortest_difference(dfa, *condition)
        if word is not None or sorted(dfa.alphabet) != alphabet:
            wrong.append(f"{logic_type} {target} over {alphabet}: {word!r}")
    assert checked > 200 and not wrong, wrong[:10]


def test_the_walk_finds_a_single_wrong_string(architect):
    """Guards the guard: 'at least 20 symbols' differs from 'at least 21' on length 20 only."""
    dfa = architect.design(LogicSpec(logic_type="MIN_LENGTH", target="20", alphabet=BINARY))
    assert len(shortest_difference(dfa, *counted(None, 22, lambda m: m >= 21))) == 20
