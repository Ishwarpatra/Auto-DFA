"""
Context-free grammars: whether a word is generated, with a parse tree.

Membership is decided by a table of spans (the idea behind CYK) filled from the
rules as written, so empty, unit and left-recursive rules need no rewriting.
"""
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, ConfigDict, model_validator

from .limits import (
    MAX_PARSE_WORK, MAX_RULE_LENGTH, MAX_RULES, MAX_TREE_NODES, MAX_TREE_WORK, MAX_VARIABLES,
    MachineError, check_names, check_symbols, check_word,
)
from .limits import bits as _bits

# (variable, start, end) -> (the order it was found in, the rule body that gave it)
Found = Dict[Tuple[str, int, int], Tuple[int, List[str]]]


class CFG(BaseModel):
    model_config = ConfigDict(extra="forbid")

    machine: Literal["cfg"] = "cfg"
    variables: List[str]
    terminals: List[str]
    start_variable: str
    rules: Dict[str, List[List[str]]]  # variable -> bodies; [] is the empty string

    @model_validator(mode="after")
    def validate_integrity(self):
        check_names(self.variables, "variable", MAX_VARIABLES)
        check_symbols(self.terminals, "terminal")
        variables, terminals = set(self.variables), set(self.terminals)
        if variables & terminals:
            raise MachineError("A name cannot be both a variable and a terminal.")
        if "\u03b5" in variables:
            raise MachineError('"\u03b5" cannot be a variable: an empty rule body ([]) means epsilon.')
        if self.start_variable not in variables:
            raise MachineError("The start variable is not one of the variables.")
        if sum(len(bodies) for bodies in self.rules.values()) > MAX_RULES:
            raise MachineError(f"At most {MAX_RULES} rules are supported.")
        for variable, bodies in self.rules.items():
            if variable not in variables:
                raise MachineError("A rule belongs to a variable that does not exist.")
            for body in bodies:
                if len(body) > MAX_RULE_LENGTH:
                    raise MachineError(f"A rule body may have at most {MAX_RULE_LENGTH} symbols.")
                if not all(symbol in variables or symbol in terminals for symbol in body):
                    raise MachineError("A rule uses a symbol that is neither a variable nor a terminal.")
        return self

    def _table(self, word: str):
        """
        (ends, found, work done). ends[X][i] has bit j set when X derives word[i:j].

        Start positions are filled from the right, so only spans that begin at
        the same place can still be growing; those are repeated until stable.
        """
        size = len(word)
        ends = {symbol: [0] * (size + 1) for symbol in [*self.variables, *self.terminals]}
        for position, symbol in enumerate(word):
            if symbol in self.terminals:  # a variable's name in the word derives nothing
                ends[symbol][position] = 1 << (position + 1)
        found: Found = {}
        work = 0

        for start in range(size, -1, -1):
            changed = True
            while changed:
                changed = False
                for variable, bodies in self.rules.items():
                    for body in bodies:
                        mask = 1 << start
                        for symbol in body:
                            following = 0
                            for middle in _bits(mask):
                                following |= ends[symbol][middle]
                                work += 1
                            mask = following
                            if not mask:
                                break
                        new = mask & ~ends[variable][start]
                        if new:
                            ends[variable][start] |= new
                            changed = True
                            for end in _bits(new):
                                found[variable, start, end] = (len(found), body)
                                work += 10  # a table entry costs more than a look-up
                        work += 1
                        if work > MAX_PARSE_WORK:
                            raise MachineError("This grammar and word are too large to decide here.")
        return ends, found, work

    def _tree(self, ends, found: Found, size: int) -> Optional[List[dict]]:
        """
        One parse tree as a list of nodes, the root first; None if it is too large
        to work out or to draw.

        Each node uses only spans found before its own, so the tree is finite
        even when the grammar has cycles.
        """
        terminals = set(self.terminals)
        nodes: List[dict] = [{"symbol": self.start_variable, "children": []}]
        waiting = [(0, self.start_variable, 0, size)]
        # (variable, start, end) -> its children's spans, last first. The same span is split once.
        splits: Dict[Tuple[str, int, int], List[Tuple[str, int, int]]] = {}
        work = 0
        while waiting:
            index, variable, start, end = waiting.pop()
            spans = splits.get((variable, start, end))
            if spans is None:
                order, body = found[variable, start, end]
                # came_from[k][q] = p: the k-th symbol of the body can derive word[p:q]
                came_from: List[Dict[int, int]] = []
                reached = [start]
                for number, symbol in enumerate(body, 1):
                    # The last symbol has to finish at `end`, so only that bit matters.
                    wanted = 1 << end if number == len(body) else (2 << end) - 1
                    step: Dict[int, int] = {}
                    for middle in reached:
                        work += 1
                        for following in _bits(ends[symbol][middle] & wanted):
                            work += 1
                            if symbol in terminals or found[symbol, middle, following][0] < order:
                                step.setdefault(following, middle)
                        if work > MAX_TREE_WORK:
                            return None
                    came_from.append(step)
                    reached = list(step)

                spans = []
                position = end
                for symbol, step in zip(reversed(body), reversed(came_from)):
                    spans.append((symbol, step[position], position))
                    position = step[position]
                splits[variable, start, end] = spans

            for symbol, left, right in reversed(spans):
                if len(nodes) >= MAX_TREE_NODES:
                    return None
                child = len(nodes)
                nodes[index]["children"].append(child)
                if symbol in terminals:
                    nodes.append({"symbol": symbol})
                else:
                    nodes.append({"symbol": symbol, "children": []})
                    waiting.append((child, symbol, left, right))
        return nodes

    def membership(self, word: str) -> Tuple[bool, int]:
        """Whether the word is generated, and how much work it took to tell."""
        ends, _, work = self._table(word)
        return bool(ends[self.start_variable][0] >> len(word) & 1), work

    def accepts(self, word: str) -> bool:
        return self.membership(word)[0]

    def run(self, word: str) -> dict:
        check_word(word, self.terminals)
        ends, found, _ = self._table(word)
        accepted = bool(ends[self.start_variable][0] >> len(word) & 1)
        result = {
            "machine": "cfg",
            "word": word,
            "outcome": "accepted" if accepted else "rejected",
            "tree": self._tree(ends, found, len(word)) if accepted else None,
        }
        if accepted and result["tree"] is None:
            result["tree_note"] = "The parse tree is too large to draw. The answer itself is complete."
        return result
