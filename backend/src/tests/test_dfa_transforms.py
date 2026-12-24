"""
Completing, cleaning up, minimizing and combining DFAs must not change the language.
"""
import itertools
import random

from core.models import DFA
from core.optimizer import DFAOptimizer, cleanup_dfa
from core.product import ProductConstructionEngine

engine = ProductConstructionEngine()
WORDS = ["".join(w) for n in range(8) for w in itertools.product("01", repeat=n)]


def language(dfa: DFA):
    return [dfa.accepts(w) for w in WORDS]


def random_partial_dfas(count=300):
    rng = random.Random(1)
    for _ in range(count):
        states = [f"q{i}" for i in range(rng.randint(1, 4))]
        yield DFA(
            states=states,
            alphabet=["0", "1"],
            transitions={s: {c: rng.choice(states) for c in "01" if rng.random() < 0.7} for s in states},
            start_state="q0",
            accept_states=[s for s in states if rng.random() < 0.4],
        )


def minimal_size(dfa: DFA) -> int:
    """Number of distinct behaviours of the reachable states, None being the trap."""
    reached = {dfa.start_state}
    frontier = [dfa.start_state]
    while frontier:
        state = frontier.pop()
        for c in dfa.alphabet:
            nxt = dfa.transitions.get(state, {}).get(c) if state else None
            if nxt not in reached:
                reached.add(nxt)
                frontier.append(nxt)

    def behaviour(state):
        results = []
        for word in WORDS:
            current = state
            for c in word:
                current = dfa.transitions.get(current, {}).get(c) if current else None
            results.append(current in dfa.accept_states)
        return tuple(results)

    return len({behaviour(s) for s in reached})


def test_cleanup_keeps_the_language():
    for dfa in random_partial_dfas():
        for keep_completeness in (True, False):
            cleaned = DFAOptimizer(verbose=False).cleanup(dfa, keep_completeness=keep_completeness)
            assert language(cleaned) == language(dfa), dfa


def test_cleanup_does_not_reuse_an_existing_state_as_the_dead_state():
    dfa = DFA(states=["q0", "q_dead"], alphabet=["0", "1"],
              transitions={"q0": {"0": "q_dead"}, "q_dead": {"0": "q_dead", "1": "q0"}},
              start_state="q0", accept_states=["q_dead"])
    assert language(cleanup_dfa(dfa, verbose=False)) == language(dfa)


def test_complete_dfa_keeps_an_existing_q_trap():
    dfa = DFA(states=["q0", "q_trap"], alphabet=["0", "1"],
              transitions={"q0": {"0": "q_trap"}, "q_trap": {"0": "q_trap", "1": "q_trap"}},
              start_state="q0", accept_states=["q_trap"])
    completed = engine.complete_dfa(dfa)
    assert language(completed) == language(dfa)
    assert all(set(completed.transitions[s]) == {"0", "1"} for s in completed.states)


def test_minimize_is_minimal_on_partial_dfas():
    for dfa in random_partial_dfas():
        minimized = engine.minimize(dfa)
        assert language(minimized) == language(dfa), dfa
        assert len(minimized.states) == minimal_size(dfa), dfa


def test_combine_with_partial_inputs_and_clashing_names():
    # "q_dead" here is an accepting state, not a place for missing transitions.
    left = DFA(states=["q0", "q_dead"], alphabet=["0", "1"],
               transitions={"q0": {"0": "q_dead"}, "q_dead": {"0": "q_dead"}},
               start_state="q0", accept_states=["q_dead"])
    right = DFA(states=["a", "a|a"], alphabet=["0", "1"],
                transitions={"a": {"0": "a", "1": "a|a"}, "a|a": {"1": "a"}},
                start_state="a", accept_states=["a|a"])
    for operation, join in (("AND", lambda x, y: x and y), ("OR", lambda x, y: x or y)):
        combined = engine.combine(left, right, operation)
        assert language(combined) == [join(x, y) for x, y in zip(language(left), language(right))]
