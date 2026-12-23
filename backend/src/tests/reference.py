"""
Reference implementations used to check the code under test.

Nothing here imports the parser, the builders, the product engine, the optimizer
or the validator. A DFA is read only through its five fields, and every
algorithm is the plain textbook one, chosen to be easy to check by eye rather
than fast.
"""

import itertools
import random


def words(alphabet, max_length):
    """Every string over the alphabet, shortest first."""
    for length in range(max_length + 1):
        for letters in itertools.product(sorted(alphabet), repeat=length):
            yield "".join(letters)


def long_words(alphabet, count, max_length, seed):
    """Seeded random strings, for lengths that cannot be listed."""
    rng = random.Random(seed)
    symbols = sorted(alphabet)
    return ["".join(rng.choice(symbols) for _ in range(rng.randint(0, max_length))) for _ in range(count)]


def run(dfa, word):
    """Simulate a possibly partial DFA. A missing transition rejects."""
    state = dfa.start_state
    for symbol in word:
        state = dfa.transitions.get(state, {}).get(symbol)
        if state is None:
            return False
    return state in dfa.accept_states


def counterexample(result, parts, combine=lambda accepted: accepted[0]):
    """
    A shortest string on which `result` is wrong, or None if it never is.

    `result` should accept a string exactly when combine() of the verdicts of the
    DFAs in `parts` is true. The walk is breadth first over tuples of states, so
    None means right on every string, of any length.
    """
    for part in parts:
        assert sorted(part.alphabet) == sorted(result.alphabet), "alphabets differ"
    machines = [result, *parts]
    symbols = sorted(result.alphabet)

    def step(dfa, state, symbol):
        return None if state is None else dfa.transitions.get(state, {}).get(symbol)

    start = tuple(dfa.start_state for dfa in machines)
    seen = {start}
    queue = [(start, "")]
    for states, word in queue:
        verdicts = [state in dfa.accept_states for dfa, state in zip(machines, states)]
        if verdicts[0] != bool(combine(verdicts[1:])):
            return word
        for symbol in symbols:
            following = tuple(step(dfa, state, symbol) for dfa, state in zip(machines, states))
            if following not in seen:
                seen.add(following)
                queue.append((following, word + symbol))
    return None


def minimal_size(dfa):
    """
    States of the minimal complete DFA, by the table-filling algorithm.

    None is the implicit reject state of a partial DFA.
    """
    reachable = [dfa.start_state]
    for state in reachable:
        for symbol in dfa.alphabet:
            following = None if state is None else dfa.transitions.get(state, {}).get(symbol)
            if following not in reachable:
                reachable.append(following)

    def step(state, symbol):
        return None if state is None else dfa.transitions.get(state, {}).get(symbol)

    pairs = list(itertools.combinations(range(len(reachable)), 2))
    index = {state: i for i, state in enumerate(reachable)}
    marked = {
        (i, j) for i, j in pairs
        if (reachable[i] in dfa.accept_states) != (reachable[j] in dfa.accept_states)
    }
    changed = True
    while changed:
        changed = False
        for i, j in pairs:
            if (i, j) in marked:
                continue
            for symbol in dfa.alphabet:
                a, b = index[step(reachable[i], symbol)], index[step(reachable[j], symbol)]
                if a != b and (min(a, b), max(a, b)) in marked:
                    marked.add((i, j))
                    changed = True
                    break
    classes = []
    for i in range(len(reachable)):
        if not any((j, i) not in marked for j in classes):
            classes.append(i)
    return len(classes)


# State names chosen to collide with the names the code under test invents.
AWKWARD_NAMES = ["q0", "q1", "q2", "s0", "s1", "s2", "dead", "q_dead", "q_dead_", "q_trap", "q_trap1",
                 "a|b", "b|c", "a", "c", "r0"]


def random_dfa(rng, cls, alphabet=None, max_states=6, partial=None):
    """A random, possibly partial, DFA built with the given model class."""
    symbols = alphabet or rng.choice([["0", "1"], ["0", "1"], ["a", "b", "c"], ["a"]])
    states = rng.sample(AWKWARD_NAMES, rng.randint(1, max_states))
    missing = rng.choice([0.0, 0.0, 0.25, 0.6]) if partial is None else partial
    transitions = {
        state: {symbol: rng.choice(states) for symbol in symbols if rng.random() >= missing}
        for state in states
    }
    return cls(
        states=states,
        alphabet=list(symbols),
        transitions=transitions,
        start_state=rng.choice(states),
        accept_states=[state for state in states if rng.random() < 0.4],
    )
