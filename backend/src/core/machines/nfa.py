"""The nondeterministic finite automaton, with or without epsilon moves."""
from typing import Callable, Dict, FrozenSet, Iterable, Iterator, List, Literal, Set, Tuple

from pydantic import BaseModel, ConfigDict, model_validator

from .base import find_run
from .limits import MAX_NFA_STATES, MachineError, check_names, check_symbols, check_word

EPSILON = ""

Config = Tuple[str, int]  # state, symbols read


class NFA(BaseModel):
    # An unknown field is refused: a misspelt one would otherwise change the machine.
    model_config = ConfigDict(extra="forbid")

    machine: Literal["nfa"] = "nfa"
    states: List[str]
    alphabet: List[str]
    start_state: str
    accept_states: List[str]
    transitions: Dict[str, Dict[str, List[str]]]  # state -> symbol or "" -> states

    @model_validator(mode="after")
    def validate_integrity(self):
        check_names(self.states, "state", MAX_NFA_STATES)
        check_symbols(self.alphabet)
        states, symbols = set(self.states), set(self.alphabet) | {EPSILON}
        if self.start_state not in states:
            raise MachineError("The start state is not one of the states.")
        if not states.issuperset(self.accept_states):
            raise MachineError("An accept state is not one of the states.")
        for state, row in self.transitions.items():
            if state not in states:
                raise MachineError("A transition leaves a state that does not exist.")
            for symbol, targets in row.items():
                if symbol not in symbols:
                    raise MachineError("A transition reads a symbol that is not in the alphabet.")
                if not states.issuperset(targets):
                    raise MachineError("A transition goes to a state that does not exist.")
                row[symbol] = list(dict.fromkeys(targets))  # listing a target twice adds nothing
        return self

    # --- sets of states ---

    def ordered(self, states: Iterable[str]) -> List[str]:
        """The states in the order the machine lists them."""
        wanted = set(states)
        return [state for state in self.states if state in wanted]

    def closure(self, states: Iterable[str]) -> Set[str]:
        """The states reachable from these by epsilon moves alone."""
        found = set(states)
        waiting = list(found)
        while waiting:
            for target in self.transitions.get(waiting.pop(), {}).get(EPSILON, []):
                if target not in found:
                    found.add(target)
                    waiting.append(target)
        return found

    def move(self, states: Iterable[str], symbol: str) -> Set[str]:
        """The states one `symbol` arrow away, before any epsilon moves."""
        return {target for state in states for target in self.transitions.get(state, {}).get(symbol, [])}

    # --- the Machine interface (machines/base.py) ---

    def start(self, word: str) -> Config:
        return self.start_state, 0

    def moves(self, config: Config, word: str) -> Iterator[Config]:
        state, position = config
        row = self.transitions.get(state, {})
        for target in row.get(EPSILON, []):
            yield target, position
        if position < len(word):
            for target in row.get(word[position], []):
                yield target, position + 1

    def is_accepting(self, config: Config, word: str) -> bool:
        state, position = config
        return position == len(word) and state in self.accept_states

    # --- running a word ---

    def _search(self, word: str):
        # Every configuration is a (state, position) pair, so this limit is never reached.
        return find_run(self, word, max_configurations=len(self.states) * (len(word) + 1))

    def accepts(self, word: str) -> bool:
        return self._search(word)[0] is True

    def acceptor(self) -> Callable[[str], bool]:
        """
        `accepts` for many words: it works on sets of states and remembers each
        step, so a large NFA is not searched again for every word.
        """
        reach = {state: self.closure([state]) for state in self.states}
        taken: Dict[Tuple[FrozenSet[str], str], FrozenSet[str]] = {}
        start, accept = frozenset(reach[self.start_state]), set(self.accept_states)

        def accepts(word: str) -> bool:
            current = start
            for symbol in word:
                if (current, symbol) not in taken:
                    targets = self.move(current, symbol)
                    taken[current, symbol] = frozenset().union(*(reach[target] for target in targets))
                current = taken[current, symbol]
            return not accept.isdisjoint(current)

        return accepts

    def run(self, word: str) -> dict:
        check_word(word, self.alphabet)
        accepted, path = self._search(word)
        active = [self.closure([self.start_state])]
        for symbol in word:
            active.append(self.closure(self.move(active[-1], symbol)))
        return {
            "machine": "nfa",
            "word": word,
            "outcome": "accepted" if accepted else "rejected",
            "path": None if path is None else [{"state": s, "position": p} for s, p in path],
            "active": [self.ordered(states) for states in active],
        }
