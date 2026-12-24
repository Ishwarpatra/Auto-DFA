"""
Minimisation by table filling, keeping every step so that it can be shown.

Round 0 marks each pair of states of which exactly one accepts. Round k marks a
pair that some symbol sends to a pair marked in round k-1. The string recorded
for a pair takes one of its states to acceptance and the other to rejection.
Pairs never marked accept the same strings, and are merged.
"""
from itertools import combinations
from typing import Any, Dict, List, Optional, Tuple

from ..models import DFA
from ..validator import DeterministicValidator
from .compare import find_difference

# A table of this many states has 780 pairs, which is already more than a student can read.
MAX_STATES = 40

_Pair = Tuple[str, str]


def _unused(base: str, taken) -> str:
    name, number = base, 0
    while name in taken:
        number += 1
        name = f"{base}{number}"
    return name


def minimise_steps(dfa: DFA) -> Dict[str, Any]:
    """
    The steps that turn a DFA into the smallest one for the same language.

    Returns removed (unreachable states), added_trap (the state given the missing
    arrows, or None), states (the rows of the table), rounds, groups and minimal.
    Raises ValueError for a broken or too large machine.
    """
    ok, message = DeterministicValidator.validate_structure(dfa)
    if not ok:
        raise ValueError(message)
    states = list(dict.fromkeys(dfa.states))
    if len(states) > MAX_STATES:
        raise ValueError(f"Minimisation is shown for at most {MAX_STATES} states.")
    symbols = sorted(set(dfa.alphabet))

    delta = {state: dict(dfa.transitions.get(state, {})) for state in states}
    reachable = [dfa.start_state]
    for state in reachable:
        for symbol in symbols:
            following = delta[state].get(symbol)
            if following is not None and following not in reachable:
                reachable.append(following)
    kept = [state for state in states if state in reachable]
    removed = [state for state in states if state not in reachable]

    trap: Optional[str] = None
    if any(symbol not in delta[state] for state in kept for symbol in symbols):
        trap = _unused("trap", states)
        kept.append(trap)
        delta[trap] = {}
        for state in kept:
            for symbol in symbols:
                delta[state].setdefault(symbol, trap)

    order = {state: index for index, state in enumerate(kept)}
    accepting = set(dfa.accept_states) & set(kept)
    word_of: Dict[_Pair, str] = {}
    latest: List[Dict[str, Any]] = [
        {"pair": [p, q], "word": "", "because": None}
        for p, q in combinations(kept, 2) if (p in accepting) != (q in accepting)
    ]
    rounds: List[Dict[str, Any]] = []
    while latest:
        rounds.append({"round": len(rounds), "marked": latest})
        word_of.update({(mark["pair"][0], mark["pair"][1]): mark["word"] for mark in latest})
        previous = {(mark["pair"][0], mark["pair"][1]) for mark in latest}
        latest = []
        for p, q in combinations(kept, 2):
            if (p, q) in word_of:
                continue
            for symbol in symbols:
                a, b = sorted((delta[p][symbol], delta[q][symbol]), key=order.__getitem__)
                if (a, b) in previous:
                    latest.append({
                        "pair": [p, q],
                        "word": symbol + word_of[(a, b)],
                        "because": {"symbol": symbol, "pair": [a, b]},
                    })
                    break

    groups: List[List[str]] = []
    group_of: Dict[str, int] = {}
    for state in kept:
        if state in group_of:
            continue
        group = [state] + [other for other in kept[order[state] + 1:] if (state, other) not in word_of]
        for member in group:
            group_of[member] = len(groups)
        groups.append(group)

    names: List[str] = []
    for group in groups:
        name = group[0] if len(group) == 1 else "{" + ",".join(group) + "}"
        names.append(_unused(name, set(names) | (set(kept) - set(group))))
    minimal = DFA(
        states=names,
        alphabet=symbols,
        transitions={
            names[i]: {symbol: names[group_of[delta[group[0]][symbol]]] for symbol in symbols}
            for i, group in enumerate(groups)
        },
        start_state=names[group_of[dfa.start_state]],
        accept_states=[names[i] for i, group in enumerate(groups) if group[0] in accepting],
    )
    if find_difference(dfa, minimal) is not None:
        raise RuntimeError("Minimisation changed the language; nothing is shown.")

    return {
        "removed": removed,
        "added_trap": trap,
        "states": kept,
        "rounds": rounds,
        "groups": groups,
        "minimal": minimal.model_dump(),
    }
