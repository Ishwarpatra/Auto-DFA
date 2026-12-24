"""The nondeterministic pushdown automaton, and the PDA of a grammar."""
from typing import Dict, Iterator, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, model_validator

from .base import find_run
from .cfg import CFG
from .limits import (
    MAX_PDA_MOVES, MAX_RULE_LENGTH, MAX_STACK_HEIGHT, MAX_STACK_SYMBOLS, MAX_STATES, MAX_STEPS,
    MachineError, check_names, check_same, check_symbols, check_word,
)

EPSILON = ""

Config = Tuple[str, int, Tuple[str, ...]]  # state, symbols read, stack with its top first
AcceptBy = Literal["final_state", "empty_stack"]

# The grammar-to-PDA check runs on many words, so each gets a smaller search.
CHECK_STEPS = 1000
CHECK_STACK_HEIGHT = 30
CHECK_WORDS = 200


class PDA(BaseModel):
    model_config = ConfigDict(extra="forbid")

    machine: Literal["pda"] = "pda"
    states: List[str]
    alphabet: List[str]
    stack_alphabet: List[str]
    start_state: str
    start_symbol: str
    accept_states: List[str]
    accept_by: AcceptBy = "final_state"
    # state -> symbol or "" -> stack top -> [(next state, symbols to push, new top first)]
    transitions: Dict[str, Dict[str, Dict[str, List[Tuple[str, List[str]]]]]]

    @model_validator(mode="after")
    def validate_integrity(self):
        check_names(self.states, "state", MAX_STATES)
        check_symbols(self.alphabet)
        check_names(self.stack_alphabet, "stack symbol", MAX_STACK_SYMBOLS)
        states, stack = set(self.states), set(self.stack_alphabet)
        symbols = set(self.alphabet) | {EPSILON}
        if self.start_state not in states:
            raise MachineError("The start state is not one of the states.")
        if not states.issuperset(self.accept_states):
            raise MachineError("An accept state is not one of the states.")
        if self.start_symbol not in stack:
            raise MachineError("The start symbol is not in the stack alphabet.")
        count = 0
        for state, by_symbol in self.transitions.items():
            if state not in states:
                raise MachineError("A transition leaves a state that does not exist.")
            for symbol, by_top in by_symbol.items():
                if symbol not in symbols:
                    raise MachineError("A transition reads a symbol that is not in the alphabet.")
                for top, moves in by_top.items():
                    if top not in stack:
                        raise MachineError("A transition pops a symbol that is not in the stack alphabet.")
                    count += len(moves)
                    for target, push in moves:
                        if target not in states:
                            raise MachineError("A transition goes to a state that does not exist.")
                        if len(push) > MAX_RULE_LENGTH:
                            raise MachineError(f"A transition may push at most {MAX_RULE_LENGTH} symbols.")
                        if not stack.issuperset(push):
                            raise MachineError("A transition pushes a symbol that is not in the stack alphabet.")
        if count > MAX_PDA_MOVES:
            raise MachineError(f"At most {MAX_PDA_MOVES} transitions are supported.")
        return self

    # --- the Machine interface (machines/base.py) ---

    def start(self, word: str) -> Config:
        return self.start_state, 0, (self.start_symbol,)

    def moves(self, config: Config, word: str) -> Iterator[Config]:
        state, position, stack = config
        if not stack:
            return  # every move pops a symbol
        by_symbol = self.transitions.get(state, {})
        reads = [(EPSILON, position)]
        if position < len(word):
            reads.append((word[position], position + 1))
        for symbol, following in reads:
            for target, push in by_symbol.get(symbol, {}).get(stack[0], []):
                yield target, following, (*push, *stack[1:])

    def is_accepting(self, config: Config, word: str) -> bool:
        state, position, stack = config
        if position != len(word):
            return False
        return not stack if self.accept_by == "empty_stack" else state in self.accept_states

    # --- running a word ---

    def search(self, word: str, max_steps: int = MAX_STEPS, max_stack: int = MAX_STACK_HEIGHT,
               fewest: Optional[Dict[str, float]] = None) -> Tuple[Optional[bool], Optional[List[Config]]]:
        """
        (True, run), (False, None), or (None, None) when a limit hid part of the search.

        `fewest` is only for a PDA that can accept no run before popping everything
        above its bottom symbol: see _fewest_to_pop.
        """
        bounded = _BoundedStack(self, max_stack, fewest)
        accepted, path = find_run(bounded, word, max_steps)
        if accepted is False and bounded.cut:
            return None, None
        return accepted, path

    def run(self, word: str) -> dict:
        check_word(word, self.alphabet)
        accepted, path = self.search(word)
        return {
            "machine": "pda",
            "word": word,
            "outcome": {True: "accepted", False: "rejected", None: "undecided"}[accepted],
            "limit": MAX_STEPS,
            "stack_limit": MAX_STACK_HEIGHT,
            "path": None if path is None else
                    [{"state": s, "position": p, "stack": list(stack)} for s, p, stack in path],
        }


class _BoundedStack:
    """A PDA that does not follow a run whose stack grows too high, and remembers that it did not."""

    def __init__(self, pda: PDA, max_stack: int, fewest: Optional[Dict[str, float]] = None):
        self.pda = pda
        self.max_stack = max_stack
        self.fewest = fewest
        self.cut = False

    def start(self, word: str) -> Config:
        return self.pda.start(word)

    def moves(self, config: Config, word: str) -> Iterator[Config]:
        for following in self.pda.moves(config, word):
            _, position, stack = following
            if self.fewest and sum(self.fewest[symbol] for symbol in stack[:-1]) > len(word) - position:
                continue  # more to pop than there is input left: this run cannot accept
            if len(stack) > self.max_stack:
                self.cut = True
            else:
                yield following

    def is_accepting(self, config: Config, word: str) -> bool:
        return self.pda.is_accepting(config, word)


def _fewest_to_pop(pda: PDA) -> Dict[str, float]:
    """A lower bound, for each stack symbol, on the input read before it is gone."""
    fewest = {symbol: float("inf") for symbol in pda.stack_alphabet}
    changed = True
    while changed:
        changed = False
        for by_symbol in pda.transitions.values():
            for symbol, by_top in by_symbol.items():
                for top, moves in by_top.items():
                    for _, push in moves:
                        cost = len(symbol) + sum(fewest[pushed] for pushed in push)
                        if cost < fewest[top]:
                            fewest[top], changed = cost, True
    return fewest


def cfg_to_pda(cfg: CFG, accept_by: AcceptBy = "final_state") -> dict:
    """
    The textbook top-down PDA of a grammar: replace a variable on top of the
    stack by a rule body, and match a terminal on top against the input.
    """
    used = set(cfg.variables) | set(cfg.terminals)
    bottom = next(name for name in ("Z", "Z0", "$", *(f"Z{i}" for i in range(1, 100))) if name not in used)

    on_epsilon: Dict[str, list] = {
        variable: [("q1", list(body)) for body in bodies]
        for variable, bodies in cfg.rules.items() if bodies
    }
    on_epsilon[bottom] = [("q2", [] if accept_by == "empty_stack" else [bottom])]
    loop: Dict[str, Dict[str, list]] = {EPSILON: on_epsilon}
    for terminal in cfg.terminals:
        loop[terminal] = {terminal: [("q1", [])]}

    pda = PDA(
        states=["q0", "q1", "q2"],
        alphabet=list(cfg.terminals),
        stack_alphabet=[bottom, *cfg.variables, *cfg.terminals],
        start_state="q0",
        start_symbol=bottom,
        accept_states=[] if accept_by == "empty_stack" else ["q2"],
        accept_by=accept_by,
        transitions={"q0": {EPSILON: {bottom: [("q1", [cfg.start_variable, bottom])]}}, "q1": loop},
    )

    # This PDA accepts only once it is back down to its bottom symbol, so runs that
    # cannot get there may be dropped. Without this, left recursion never ends.
    fewest = _fewest_to_pop(pda)

    def by_pda(word: str) -> Optional[bool]:
        return pda.search(word, CHECK_STEPS, CHECK_STACK_HEIGHT, fewest)[0]

    return {"pda": pda, "checked": check_same(cfg.accepts, by_pda, cfg.terminals, CHECK_WORDS)}
