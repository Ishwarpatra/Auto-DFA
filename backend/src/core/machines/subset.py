"""Subset construction: an NFA to a DFA, one recorded step at a time."""
import string

from .dfa import DFA
from .limits import MAX_DFA_STATES, MachineError, check_same
from .nfa import NFA


def _letters(index: int) -> str:
    """A, B, ... Z, AA, AB, ..."""
    name = ""
    index += 1
    while index:
        index, letter = divmod(index - 1, 26)
        name = string.ascii_uppercase[letter] + name
    return name


def subset_construction(nfa: NFA, max_states: int = MAX_DFA_STATES) -> dict:
    """
    The DFA, the set of NFA states behind each DFA state, and the steps taken.

    The DFA is total: the empty set is its dead state. It is not minimized.
    Raises MachineError rather than return part of a DFA.
    """
    start = frozenset(nfa.closure([nfa.start_state]))
    names = {start: _letters(0)}
    subsets = [start]
    transitions: dict = {}
    steps = []

    for subset in subsets:  # grows while it is walked: breadth first
        source = names[subset]
        row = transitions[source] = {}
        for symbol in nfa.alphabet:
            moved = nfa.move(subset, symbol)
            closed = frozenset(nfa.closure(moved))
            new = closed not in names
            if new:
                if len(names) >= max_states:
                    raise MachineError(f"The DFA needs more than {max_states} states.")
                names[closed] = _letters(len(names))
                subsets.append(closed)
            row[symbol] = names[closed]
            steps.append({
                "from": source,
                "symbol": symbol,
                "move": nfa.ordered(moved),
                "closure": nfa.ordered(closed),
                "to": names[closed],
                "new": new,
            })

    accept = set(nfa.accept_states)
    dfa = DFA(
        states=[names[subset] for subset in subsets],
        alphabet=list(nfa.alphabet),
        transitions=transitions,
        start_state=names[start],
        accept_states=[names[subset] for subset in subsets if subset & accept],
    )
    return {
        "dfa": dfa,
        "subsets": {names[subset]: nfa.ordered(subset) for subset in subsets},
        "steps": steps,
        "checked": check_same(nfa.accepts, dfa.accepts, nfa.alphabet),
    }
