"""
The interface every machine type implements, and the simulator they share.

A machine is described by the configurations it can be in while it reads a
word. For a DFA a configuration is (state, position). An NFA uses the same
pairs and may have several moves from one; a pushdown automaton adds its stack;
a Turing machine holds its tape and head. docs/architecture.md describes how to
add a type.
"""
from collections import deque
from typing import Dict, Hashable, Iterable, List, Optional, Protocol, Tuple, TypeVar

Config = TypeVar("Config", bound=Hashable)


class Machine(Protocol[Config]):
    def start(self, word: str) -> Config:
        """The configuration before anything is read."""

    def moves(self, config: Config, word: str) -> Iterable[Config]:
        """The configurations one step away. None at all means this run has halted."""

    def is_accepting(self, config: Config, word: str) -> bool:
        """Whether a run that reaches this configuration accepts the word."""


def find_run(machine: Machine[Config], word: str,
             max_configurations: int) -> Tuple[Optional[bool], Optional[List[Config]]]:
    """
    Run a machine on a word, following every possible run, breadth first.

    (True, run): some run accepts; `run` is a shortest one, from the start
    configuration to the accepting one. (False, None): no run accepts.
    (None, None): the limit was reached first, so the answer is unknown.
    """
    first = machine.start(word)
    previous: Dict[Config, Optional[Config]] = {first: None}
    waiting = deque([first])
    while waiting:
        config = waiting.popleft()
        if machine.is_accepting(config, word):
            path = [config]
            while (earlier := previous[path[-1]]) is not None:
                path.append(earlier)
            return True, path[::-1]
        for following in machine.moves(config, word):
            if following not in previous:
                if len(previous) >= max_configurations:
                    return None, None
                previous[following] = config
                waiting.append(following)
    return False, None


def simulate(machine: Machine[Config], word: str, max_configurations: int) -> Optional[bool]:
    """
    Whether some run of the machine accepts the word.

    True: some run accepts. False: no run does. None: the limit was reached
    first, so the answer is unknown. A caller must not read None as a rejection
    for a machine that need not halt.
    """
    return find_run(machine, word, max_configurations)[0]
