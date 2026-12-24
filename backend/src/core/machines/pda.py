"""The nondeterministic pushdown automaton, and the PDA of a grammar."""
from typing import Dict, Iterator, List, Literal, Optional, Set, Tuple

from pydantic import BaseModel, ConfigDict, model_validator

from .base import find_run
from .cfg import CFG
from .limits import (
    MAX_PATH_SYMBOLS, MAX_PDA_MOVES, MAX_RULE_LENGTH, MAX_SEARCH_WORK, MAX_STACK_HEIGHT, MAX_STACK_SYMBOLS, MAX_STATES, MAX_STEPS,
    MachineError, check_names, check_same, check_symbols, check_word,
)

EPSILON = ""

Config = Tuple[str, int, Tuple[str, ...]]  # state, symbols read, stack with its top first
AcceptBy = Literal["final_state", "empty_stack"]

# The grammar-to-PDA check runs on many words, so each gets a smaller search.
CHECK_STEPS = 1000
CHECK_STACK_HEIGHT = 30
CHECK_WORDS = 200
MOVE_COST = 10  # what building a configuration costs besides its stack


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
                    # The same move twice adds no run, only work.
                    by_top[top] = list({(target, tuple(push)): (target, push) for target, push in moves}.values())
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
               budget: "Optional[_Budget]" = None,
               pruning: "Optional[_Pruning]" = None) -> Tuple[Optional[bool], Optional[List[Config]]]:
        """
        (True, run), (False, None), or (None, None) when a limit hid part of the search.

        Many searches of one PDA can share a `budget` of work, and its `pruning`.
        """
        bounded = _Bounded(self, max_stack, budget or _Budget(), pruning or _Pruning(self))
        accepted, path = find_run(bounded, word, max_steps)
        if accepted is False and bounded.cut:
            return None, None
        return accepted, path

    def run(self, word: str) -> dict:
        check_word(word, self.alphabet)
        accepted, path = self.search(word)
        too_large = path is not None and sum(len(stack) + 1 for _, _, stack in path) > MAX_PATH_SYMBOLS
        if too_large:
            path = None
        result = {
            "machine": "pda",
            "word": word,
            "outcome": {True: "accepted", False: "rejected", None: "undecided"}[accepted],
            "limit": MAX_STEPS,
            "stack_limit": MAX_STACK_HEIGHT,
            "path": None if path is None else
                    [{"state": s, "position": p, "stack": list(stack)} for s, p, stack in path],
        }
        if too_large:
            result["path_note"] = "The accepting run is too large to show. The answer itself is complete."
        return result


# --- pruning: a configuration is dropped only when no run from it can accept ---

def _moves_of(pda: PDA) -> Iterator[Tuple[str, str, str, List[str]]]:
    """(symbol read or "", stack top, next state, symbols pushed) for every transition."""
    for by_symbol in pda.transitions.values():
        for read, by_top in by_symbol.items():
            for top, moves in by_top.items():
                for target, push in moves:
                    yield read, top, target, push


def _can_start(pda: PDA) -> Tuple[Dict[str, Set[str]], Dict[str, bool]]:
    """
    For each stack symbol: the input symbols that can be the first one read while
    it is being removed, and whether it can be removed without reading. States
    are ignored, so both may say yes too often, never too rarely.
    """
    first: Dict[str, Set[str]] = {symbol: set() for symbol in pda.stack_alphabet}
    silent = {symbol: False for symbol in pda.stack_alphabet}
    changed = True
    while changed:
        changed = False
        for read, top, _, push in _moves_of(pda):
            found, all_silent = ({read}, False) if read else (set(), True)
            if not read:
                for pushed in push:
                    found |= first[pushed]
                    if not silent[pushed]:
                        all_silent = False
                        break
            if not found <= first[top] or (all_silent and not silent[top]):
                first[top] |= found
                silent[top] = silent[top] or all_silent
                changed = True
    return first, silent


def _fewest_to_pop(pda: PDA) -> Dict[str, float]:
    """A lower bound, for each stack symbol, on the input read before it is gone."""
    fewest = {symbol: float("inf") for symbol in pda.stack_alphabet}
    changed = True
    while changed:
        changed = False
        for read, top, _, push in _moves_of(pda):
            cost = len(read) + sum(fewest[pushed] for pushed in push)
            if cost < fewest[top]:
                fewest[top], changed = cost, True
    return fewest


def _kept_when_accepting(pda: PDA) -> Optional[int]:
    """
    How many cells at the bottom of the stack need not be popped before accepting:
    0 for empty stack, 1 for a PDA that only accepts once it is back down to its
    start symbol (the grammar converter's shape), None when it may accept with anything.
    """
    if pda.accept_by == "empty_stack":
        return 0
    bottom = pda.start_symbol
    for _, top, target, push in _moves_of(pda):
        if bottom in (push[:-1] if top == bottom else push):
            return None  # the start symbol may appear higher up
        if target in pda.accept_states and not (top == bottom and push in ([], [bottom])):
            return None
    return 1


class _Pruning:
    """What tells that no run from a configuration can accept."""

    def __init__(self, pda: PDA):
        self.first, self.silent = _can_start(pda)
        self.fewest = _fewest_to_pop(pda)
        self.kept = _kept_when_accepting(pda)

    def cannot_accept(self, stack: Tuple[str, ...], word: str, position: int) -> bool:
        if self.kept is not None:
            needed = sum(map(self.fewest.__getitem__, stack[:len(stack) - self.kept]))
            if needed > len(word) - position:
                return True  # more to pop than there is input left
        if position == len(word):
            return False
        # The next symbol must be read by the top, or by one below it once those above are gone.
        for symbol in stack:
            if word[position] in self.first[symbol]:
                return False
            if not self.silent[symbol]:
                return True
        return True


class _Budget:
    """Work left, shared by every search that is given this object."""

    def __init__(self):
        self.left = MAX_SEARCH_WORK


class _Bounded:
    """
    A PDA without the runs that cannot accept, or that a limit stops. Only the
    second kind is remembered in `cut`: it makes the answer unknown.
    """

    def __init__(self, pda: PDA, max_stack: int, budget: _Budget, pruning: _Pruning):
        self.pda = pda
        self.max_stack = max_stack
        self.budget = budget
        self.pruning = pruning
        self.cut = False

    def start(self, word: str) -> Config:
        return self.pda.start(word)

    def moves(self, config: Config, word: str) -> Iterator[Config]:
        if self.budget.left < 0:
            self.cut = True
            return
        for following in self.pda.moves(config, word):
            _, position, stack = following
            # Charged before anything is decided: a configuration that is dropped
            # or already known has cost as much to build and look at.
            self.budget.left -= len(stack) + MOVE_COST
            if self.budget.left < 0:
                self.cut = True
                return
            if self.pruning.cannot_accept(stack, word, position):
                continue
            if len(stack) > self.max_stack:
                self.cut = True
            else:
                yield following

    def is_accepting(self, config: Config, word: str) -> bool:
        return self.pda.is_accepting(config, word)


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

    # One budget for the whole check, both sides. Short words come first, so when
    # it runs out it is the longest ones that are reported as not compared.
    budget, pruning = _Budget(), _Pruning(pda)

    def by_grammar(word: str) -> Optional[bool]:
        if budget.left < 0:
            return None
        try:
            generated, work = cfg.membership(word)
        except MachineError:  # too much work for even this short word
            budget.left = -1
            return None
        budget.left -= work
        return generated

    def by_pda(word: str) -> Optional[bool]:
        if budget.left < 0:
            return None
        return pda.search(word, CHECK_STEPS, CHECK_STACK_HEIGHT, budget, pruning)[0]

    return {"pda": pda, "checked": check_same(by_grammar, by_pda, cfg.terminals, CHECK_WORDS)}
