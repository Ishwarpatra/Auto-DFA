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


def grammar_words(grammar, max_length):
    """Every word up to max_length that each variable derives, by repeating the rules until nothing is new."""
    found = {variable: set() for variable in grammar["variables"]}
    changed = True
    while changed:
        changed = False
        for variable, alternatives in grammar["rules"].items():
            for body in alternatives:
                built = {""}
                for symbol in body:
                    choices = found.get(symbol, {symbol})
                    built = {left + right for left in built for right in choices
                             if len(left + right) <= max_length}
                if not built <= found[variable]:
                    found[variable] |= built
                    changed = True
    return found


def random_grammar(seed):
    """A small grammar; empty, unit and left-recursive rules all occur."""
    rng = random.Random(seed)
    variables = ["S", "A", "B"][: rng.randint(1, 3)]
    symbols = variables + ["a", "b", "a", "b"]
    rules = {v: [[rng.choice(symbols) for _ in range(rng.randint(0, 3))] for _ in range(rng.randint(1, 3))]
             for v in variables}
    return {"variables": variables, "terminals": ["a", "b"], "start_variable": "S", "rules": rules}
