"""
The interface every machine type implements, and the simulator they share.

A machine is described by the configurations it can be in while it reads a
word. For a DFA a configuration is (state, position). An NFA uses the same
pairs and may have several moves from one; a pushdown automaton adds its stack;
a Turing machine holds its tape and head. docs/architecture.md describes how to
add a type.
"""
from collections import deque
from typing import Hashable, Iterable, Optional, Protocol, TypeVar

Config = TypeVar("Config", bound=Hashable)


class Machine(Protocol[Config]):
    def start(self, word: str) -> Config:
        """The configuration before anything is read."""

    def moves(self, config: Config, word: str) -> Iterable[Config]:
        """The configurations one step away. None at all means this run has halted."""

    def is_accepting(self, config: Config, word: str) -> bool:
        """Whether a run that reaches this configuration accepts the word."""


def simulate(machine: Machine[Config], word: str, max_configurations: int) -> Optional[bool]:
    """
    Run a machine on a word, following every possible run, breadth first.

    True: some run accepts. False: no run does. None: the limit was reached
    first, so the answer is unknown. A caller must not read None as a rejection
    for a machine that need not halt.
    """
    first = machine.start(word)
    seen = {first}
    waiting = deque([first])
    while waiting:
        config = waiting.popleft()
        if machine.is_accepting(config, word):
            return True
        for following in machine.moves(config, word):
            if following not in seen:
                if len(seen) >= max_configurations:
                    return None
                seen.add(following)
                waiting.append(following)
    return False
