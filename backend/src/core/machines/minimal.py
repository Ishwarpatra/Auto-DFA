"""
The smallest NFA for a language: the fewest states, one start state, no epsilon moves.

Unlike a smallest DFA it is not unique, and there is no quick method. Every NFA
for a language folds into one machine, its universal automaton, whose states are
the intersections of the languages of the DFA states (the idea goes back to
Kameda and Weiner, 1970). So the search is for the fewest of those states that
still accept the whole language. It is complete: when it finds nothing with k
states, no NFA with k states exists.

A set is a number with one bit per member.
"""
from typing import List, Optional, Sequence, Set, Tuple

from .limits import (
    MAX_MINIMAL_DFA, MAX_MINIMAL_WORK, MAX_TIDY_WORK, MAX_UNIVERSAL_STATES, ConversionError, MachineError, bits,
)
from .nfa import NFA
from .subset import subset_construction

Arrows = List[List[int]]  # Arrows[symbol][state] = the set of states it goes to
Deterministic = List[List[Optional[int]]]  # [symbol][state] = the next state, None if no word is left

_TOO_LONG = "Finding the smallest NFA for this language would take too long."


class _Budget:
    def __init__(self, limit: int):
        self.left = limit

    def spend(self, amount: int) -> None:
        self.left -= amount
        if self.left < 0:
            raise MachineError(_TOO_LONG)


def _live_part(dfa) -> Tuple[Deterministic, int]:
    """
    A minimal DFA without its dead state, states numbered from the start state:
    the arrows and the set of accept states. Empty if it accepts nothing.
    """
    alive = set(dfa.accept_states)
    while True:
        more = {s for s in dfa.states if s not in alive and alive.intersection(dfa.transitions[s].values())}
        if not more:
            break
        alive |= more
    order = [dfa.start_state] if dfa.start_state in alive else []
    for state in order:  # grows while it is walked
        for symbol in dfa.alphabet:
            following = dfa.transitions[state][symbol]
            if following in alive and following not in order:
                order.append(following)
    number = {state: i for i, state in enumerate(order)}
    delta = [[number.get(dfa.transitions[state][symbol]) for state in order] for symbol in dfa.alphabet]
    return delta, sum(1 << number[state] for state in order if state in dfa.accept_states)


def _columns(delta: Deterministic, accept: int) -> List[int]:
    """For each set of words that can still follow: the DFA states that accept all of them."""
    found = [accept]
    seen = {accept}
    for column in found:  # the reversed DFA, walked from the accept states
        for row in delta:
            before = sum(1 << i for i, j in enumerate(row) if j is not None and column >> j & 1)
            if before and before not in seen:
                seen.add(before)
                found.append(before)
    return found


def _universal_states(columns: List[int]) -> List[int]:
    closed: Set[int] = set()
    for column in columns:
        closed |= {column & other for other in closed} | {column}
        closed.discard(0)
        if len(closed) > MAX_UNIVERSAL_STATES:
            raise MachineError(_TOO_LONG)
    return sorted(closed, key=lambda states: (-states.bit_count(), states))


def _image(row: List[Optional[int]], states: int) -> Optional[int]:
    found = 0
    for i in bits(states):
        following = row[i]
        if following is None:
            return None
        found |= 1 << following
    return found


def _complete(delta: Deterministic, accept: int, arrows: Arrows, accepting: int, start: int,
              chosen: int, budget: _Budget) -> bool:
    """
    Whether the chosen states accept every word of the DFA. They cannot accept
    any other word, because they are part of the universal automaton.
    """
    waiting = [(0, 1 << start)]
    seen = set(waiting)
    while waiting:
        state, subset = waiting.pop()
        if accept >> state & 1 and not subset & accepting:
            return False
        budget.spend(len(delta) * (1 + subset.bit_count()))
        for row, outgoing in zip(delta, arrows):
            following = row[state]
            if following is None:
                continue
            reached = 0
            for member in bits(subset):
                reached |= outgoing[member]
            reached &= chosen
            if not reached:
                return False
            if (following, reached) not in seen:
                seen.add((following, reached))
                waiting.append((following, reached))
    return True


def _search(cells: List[int], states: int, size: int, start: int, complete, budget: _Budget) -> Optional[int]:
    """A set of at most `size` states, with `start`, that accepts the language; or None."""
    seen: Set[int] = set()

    def extend(chosen: int) -> Optional[int]:
        if chosen in seen:
            return None
        seen.add(chosen)
        budget.spend(20)
        full = chosen.bit_count() >= size
        candidates = None
        for able in cells:  # every cell needs one of its states
            if not able & chosen:
                candidates = able
                break
        if candidates is None:
            if complete(chosen):
                return chosen
            candidates = ((1 << states) - 1) & ~chosen
        if not full:
            for state in bits(candidates):
                found = extend(chosen | 1 << state)
                if found is not None:
                    return found
        return None

    return extend(1 << start)


def _smallest(delta: Deterministic, accept: int, budget: _Budget) -> Optional[Tuple[List[int], Arrows, int, int]]:
    """
    A machine with fewer states than the DFA, as (states used, arrows, accept
    states, start), or None if there is none.
    """
    count = len(delta[0]) if delta else 1
    columns = _columns(delta, accept)
    universal = _universal_states(columns)
    arrows: Arrows = []
    for row in delta:
        images = [_image(row, states) for states in universal]
        arrows.append([
            0 if image is None else sum(1 << h for h, target in enumerate(universal) if not image & ~target)
            for image in images
        ])
    accepting = sum(1 << g for g, states in enumerate(universal) if not states & ~accept)
    start_states = -1
    for column in columns:
        if column & 1:
            start_states &= column
    start = universal.index(start_states)

    # A DFA state q and a column that holds it need a state made of q and of nothing outside the column.
    cells = sorted(
        {sum(1 << g for g, states in enumerate(universal) if states >> q & 1 and not states & ~column)
         for column in columns for q in bits(column)},
        key=lambda able: (able.bit_count(), able),
    )

    def complete(chosen: int) -> bool:
        return _complete(delta, accept, arrows, accepting, start, chosen, budget)

    # k states make at most 2^k - 1 live DFA states.
    for size in range(count.bit_length(), count):
        chosen = _search(cells, len(universal), size, start, complete, budget)
        if chosen is not None:
            return list(bits(chosen)), arrows, accepting, start
    return None


def _without_spare_arrows(delta: Deterministic, accept: int, used: List[int], arrows: Arrows, accepting: int,
                          start: int) -> Arrows:
    """
    The same states with arrows that add nothing taken away. This only tidies the
    answer, so when its time runs out the rest of the arrows stay.
    """
    budget = _Budget(MAX_TIDY_WORK)
    chosen = sum(1 << g for g in used)
    kept = [[targets & chosen if g in used else 0 for g, targets in enumerate(row)] for row in arrows]
    for row in kept:
        for state in used:
            for target in list(bits(row[state])):
                row[state] &= ~(1 << target)
                try:
                    needed = not _complete(delta, accept, kept, accepting, start, chosen, budget)
                except MachineError:
                    row[state] |= 1 << target
                    return kept
                if needed:
                    row[state] |= 1 << target
    return kept


def _machine(alphabet: Sequence[str], arrows: Arrows, accepting: int, start: int) -> NFA:
    """The states reachable from the start, renamed q0, q1, ... in reading order."""
    order = [start]
    for state in order:  # grows while it is walked
        for row in arrows:
            order.extend(t for t in bits(row[state]) if t not in order)
    name = {state: f"q{i}" for i, state in enumerate(order)}
    transitions = {}
    for state in order:
        leaving = {symbol: [name[t] for t in bits(arrows[i][state])]
                   for i, symbol in enumerate(alphabet) if arrows[i][state]}
        if leaving:
            transitions[name[state]] = leaving
    return NFA(
        states=list(name.values()), alphabet=list(alphabet), start_state=name[start],
        accept_states=[name[s] for s in order if accepting >> s & 1], transitions=transitions,
    )


def _check(dfa, answer: NFA) -> None:
    """Walk the two machines together: they must agree on words of every length."""
    # Every set of its states, at most: the answer is already known to be right in size.
    other = subset_construction(answer, max_states=1 << len(answer.states))["dfa"]
    waiting = [(dfa.start_state, other.start_state)]
    seen = set(waiting)
    while waiting:
        first, second = waiting.pop()
        if (first in dfa.accept_states) != (second in other.accept_states):
            raise ConversionError("The smallest NFA does not accept the same words.")
        for symbol in dfa.alphabet:
            pair = dfa.transitions[first][symbol], other.transitions[second][symbol]
            if pair not in seen:
                seen.add(pair)
                waiting.append(pair)


def minimal_nfa(nfa: NFA) -> dict:
    """An NFA with the fewest possible states for the language of this one."""
    from ..product import ProductConstructionEngine  # imported here: core.models imports this package

    dfa = ProductConstructionEngine().minimize(subset_construction(nfa)["dfa"])
    delta, accept = _live_part(dfa)
    count = len(delta[0]) if delta else (1 if accept else 0)
    if count > MAX_MINIMAL_DFA:
        raise MachineError(
            f"The smallest DFA for this language has more than {MAX_MINIMAL_DFA} states besides "
            "the dead one. The smallest NFA is only searched for up to that size."
        )
    budget = _Budget(MAX_MINIMAL_WORK)
    if not count:  # no word at all
        answer = NFA(states=["q0"], alphabet=list(nfa.alphabet), start_state="q0", accept_states=[], transitions={})
    else:
        found = _smallest(delta, accept, budget) if delta else None
        if found is None:  # the DFA itself is as small as any NFA
            plain = [[0 if j is None else 1 << j for j in row] for row in delta]
            answer = _machine(dfa.alphabet, plain, accept, 0)
        else:
            used, arrows, accepting, start = found
            arrows = _without_spare_arrows(delta, accept, used, arrows, accepting, start)
            answer = _machine(dfa.alphabet, arrows, accepting, start)
    _check(dfa, answer)
    return {
        "nfa": answer,
        "states": len(answer.states),
        "dfa_states": len(dfa.states),
        "note": "No NFA with fewer states, one start state and no epsilon moves accepts this language. "
                "Other NFAs of this size may exist.",
        "checked": {"every_word": True},
    }
