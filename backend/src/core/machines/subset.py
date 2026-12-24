"""Subset construction: an NFA to a DFA, one recorded step at a time."""
import string
from typing import List, Optional

from .dfa import DFA
from .limits import MAX_DFA_STATES, MAX_LISTED_STATES, MachineError, bits, check_same
from .nfa import EPSILON, NFA


def _letters(index: int) -> str:
    """A, B, ... Z, AA, AB, ..."""
    name = ""
    index += 1
    while index:
        index, letter = divmod(index - 1, 26)
        name = string.ascii_uppercase[letter] + name
    return name


def _union(masks: List[int], members: int) -> int:
    found = 0
    for member in bits(members):
        found |= masks[member]
    return found


def subset_construction(nfa: NFA, max_states: int = MAX_DFA_STATES) -> dict:
    """
    The DFA, the set of NFA states behind each DFA state, and the steps taken.

    The DFA is total: the empty set is its dead state. It is not minimized.
    Raises MachineError rather than return part of a DFA. Steps that would be too
    long to send are left out as a whole, with a note.
    """
    # A set of states is kept as a number with one bit per state: 256 DFA states
    # times 36 symbols over 120 states is too slow with Python sets.
    index = {state: i for i, state in enumerate(nfa.states)}

    def as_mask(states) -> int:
        return sum(1 << index[state] for state in set(states))

    def listed(mask: int) -> List[str]:
        return [nfa.states[i] for i in bits(mask)]

    def arrows(symbol: str) -> List[int]:
        return [as_mask(nfa.transitions.get(state, {}).get(symbol, [])) for state in nfa.states]

    epsilon = arrows(EPSILON)
    closure = []  # per state, what epsilon moves alone reach from it
    for i in range(len(nfa.states)):
        found = waiting = 1 << i
        while waiting:
            waiting = _union(epsilon, waiting) & ~found
            found |= waiting
        closure.append(found)
    by_symbol = {symbol: arrows(symbol) for symbol in nfa.alphabet}

    start = closure[index[nfa.start_state]]
    names = {start: _letters(0)}
    subsets = [start]
    transitions: dict = {}
    steps: Optional[list] = []
    names_listed = 0

    for subset in subsets:  # grows while it is walked: breadth first
        source = names[subset]
        row = transitions[source] = {}
        for symbol in nfa.alphabet:
            moved = _union(by_symbol[symbol], subset)
            closed = _union(closure, moved)
            new = closed not in names
            if new:
                if len(names) >= max_states:
                    raise MachineError(f"The DFA needs more than {max_states} states.")
                names[closed] = _letters(len(names))
                subsets.append(closed)
            row[symbol] = names[closed]
            if steps is None:
                continue
            names_listed += moved.bit_count() + closed.bit_count()
            if names_listed > MAX_LISTED_STATES:
                steps = None
                continue
            steps.append({
                "from": source,
                "symbol": symbol,
                "move": listed(moved),
                "closure": listed(closed),
                "to": names[closed],
                "new": new,
            })

    accept = as_mask(nfa.accept_states)
    dfa = DFA(
        states=[names[subset] for subset in subsets],
        alphabet=list(nfa.alphabet),
        transitions=transitions,
        start_state=names[start],
        accept_states=[names[subset] for subset in subsets if subset & accept],
    )
    result = {
        "dfa": dfa,
        "subsets": {names[subset]: listed(subset) for subset in subsets},
        "steps": steps,
        "checked": check_same(nfa.acceptor(), dfa.accepts, nfa.alphabet),
    }
    if steps is None:
        result["steps_note"] = "The steps are too large to show. The DFA and its sets of states are complete."
    return result
