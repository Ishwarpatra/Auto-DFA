"""
Reference implementations for the machine types (NFA, regex, grammar, PDA, TM).

Nothing here imports the code under test. A machine is read only as the JSON
object docs/machine_formats.md describes, and every algorithm is written to be
easy to check by eye rather than fast.
"""
import random


def _closure(nfa, states):
    """Add epsilon targets until nothing changes."""
    found = set(states)
    while True:
        more = {target for state in found for target in nfa["transitions"].get(state, {}).get("", [])}
        if more <= found:
            return frozenset(found)
        found |= more


def _step(nfa, states, symbol):
    return _closure(nfa, {t for s in states for t in nfa["transitions"].get(s, {}).get(symbol, [])})


def nfa_accepts(nfa, word):
    states = _closure(nfa, {nfa["start_state"]})
    for symbol in word:
        states = _step(nfa, states, symbol)
    return bool(states & set(nfa["accept_states"]))


def same_language(nfa, dfa):
    """
    Walk the NFA and a total DFA together over every reachable pair. True means
    they agree on strings of every length, not only on the ones tried.
    """
    start = (_closure(nfa, {nfa["start_state"]}), dfa.start_state)
    seen = {start}
    waiting = [start]
    while waiting:
        states, state = waiting.pop()
        if bool(states & set(nfa["accept_states"])) != (state in dfa.accept_states):
            return False
        for symbol in nfa["alphabet"]:
            pair = (_step(nfa, states, symbol), dfa.transitions[state][symbol])
            if pair not in seen:
                seen.add(pair)
                waiting.append(pair)
    return True


def random_nfa(seed):
    rng = random.Random(seed)
    states = [f"q{i}" for i in range(rng.randint(1, 5))]
    alphabet = ["a", "b"][: rng.randint(1, 2)]
    transitions = {}
    for state in states:
        for symbol in alphabet + [""]:
            chance = 0.12 if symbol == "" else 0.3
            targets = [t for t in states if rng.random() < chance]
            if targets:
                transitions.setdefault(state, {})[symbol] = targets
    return {
        "states": states,
        "alphabet": alphabet,
        "start_state": rng.choice(states),
        "accept_states": [s for s in states if rng.random() < 0.3],
        "transitions": transitions,
    }
