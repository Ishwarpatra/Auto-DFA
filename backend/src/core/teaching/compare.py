"""
Do two DFAs accept the same strings? The answer is exact, for strings of every
length. Used for marking, and meant to be shared by anything else that needs it.

    difference = find_difference(expected, answer)
    if difference is None:      # the same language
        ...
    else:                       # difference.word may be "", the empty string
        ...
"""
from collections import deque
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from ..models import DFA
from ..validator import DeterministicValidator

# Pairs of states walked before giving up.
MAX_PAIRS = 200_000

# None stands for "no transition": the machine rejects from then on.
_Pair = Tuple[Optional[str], Optional[str]]


class TooLarge(ValueError):
    """The comparison did not finish, so nothing is known about the two machines."""


@dataclass(frozen=True)
class Difference:
    """A string on which two machines disagree."""
    word: str            # a shortest one; "" is the empty string
    first_accepts: bool  # what the first machine says; the second says the opposite


def find_difference(first: DFA, second: DFA) -> Optional[Difference]:
    """
    None if both machines accept exactly the same strings. Otherwise a shortest
    string on which they differ (the first in symbol order among the shortest).

    A missing transition rejects. Raises ValueError if the alphabets differ, a
    symbol is not one character or a machine is broken, and TooLarge (also a
    ValueError) if the machines are too big to compare.
    """
    for machine in (first, second):
        ok, message = DeterministicValidator.validate_structure(machine)
        if not ok:
            raise ValueError(message)
        if any(len(symbol) != 1 for symbol in machine.alphabet):
            raise ValueError("Every symbol must be a single character.")
    if set(first.alphabet) != set(second.alphabet):
        raise ValueError(f"The alphabets differ: {sorted(first.alphabet)} and {sorted(second.alphabet)}.")

    symbols = sorted(set(first.alphabet))
    accepting = set(first.accept_states), set(second.accept_states)
    start: _Pair = (first.start_state, second.start_state)
    came_from: Dict[_Pair, Optional[Tuple[_Pair, str]]] = {start: None}
    queue = deque([start])
    while queue:
        pair = queue.popleft()
        says_first = pair[0] in accepting[0]
        if says_first != (pair[1] in accepting[1]):
            return Difference(_word(came_from, pair), says_first)
        for symbol in symbols:
            following = (
                None if pair[0] is None else first.transitions.get(pair[0], {}).get(symbol),
                None if pair[1] is None else second.transitions.get(pair[1], {}).get(symbol),
            )
            if following not in came_from:
                if len(came_from) >= MAX_PAIRS:
                    raise TooLarge("These machines are too large to compare.")
                came_from[following] = (pair, symbol)
                queue.append(following)
    return None


def _word(came_from: Dict[_Pair, Optional[Tuple[_Pair, str]]], pair: _Pair) -> str:
    symbols: List[str] = []
    step = came_from[pair]
    while step is not None:
        pair, symbol = step
        symbols.append(symbol)
        step = came_from[pair]
    return "".join(reversed(symbols))
