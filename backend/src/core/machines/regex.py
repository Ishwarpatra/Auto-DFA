"""
A regular expression to an NFA by Thompson's construction, one step at a time.

The textbook syntax: "+" or "|" is "or", "*" is "zero or more", side by side is
"followed by", "\u03b5" (or "\u03bb") is the empty string and "\u2205" the empty set. There is
no "one or more" sign. Symbols are letters and digits; spaces are ignored.
"""
import string
from typing import Dict, List, Tuple

from .limits import MAX_NFA_STATES, MAX_SYMBOLS, MachineError, check_same
from .nfa import NFA

MAX_REGEX_LENGTH = 100

_SYMBOLS = set(string.ascii_letters + string.digits)
_UNION, _CONCAT, _STAR = 1, 2, 3  # how tightly each operator binds

# A node is (rule, symbol) for a leaf, (rule, child, ...) otherwise.
Node = tuple


def parse(text: str) -> Node:
    if len(text) > MAX_REGEX_LENGTH:
        raise MachineError(f"Expressions longer than {MAX_REGEX_LENGTH} characters are not supported.")
    tokens = [(char, position) for position, char in enumerate(text, 1) if not char.isspace()]
    if not tokens:
        raise MachineError('The expression is empty. Write "\u03b5" for the empty string.')
    index = 0

    def peek() -> str:
        return tokens[index][0] if index < len(tokens) else ""

    def unexpected() -> MachineError:
        if index == len(tokens):
            return MachineError("The expression ends where a symbol or '(' was expected.")
        char, position = tokens[index]
        return MachineError(f"Unexpected {char!r} at position {position}.")

    def union() -> Node:
        nonlocal index
        node = concat()
        while peek() in ("+", "|"):
            index += 1
            node = ("union", node, concat())
        return node

    def concat() -> Node:
        node = starred()
        while peek() not in ("", "+", "|", ")"):
            node = ("concatenation", node, starred())
        return node

    def starred() -> Node:
        nonlocal index
        node = atom()
        while peek() == "*":
            index += 1
            node = ("star", node)
        return node

    def atom() -> Node:
        nonlocal index
        char = peek()
        if char == "(":
            index += 1
            node = union()
            if peek() != ")":
                raise MachineError("A ')' is missing.")
        elif char in _SYMBOLS:
            node = ("symbol", char)
        elif char in ("\u03b5", "\u03bb"):
            node = ("epsilon",)
        elif char == "\u2205":
            node = ("empty set",)
        else:
            raise unexpected()
        index += 1
        return node

    tree = union()
    if index < len(tokens):
        raise unexpected()
    return tree


def render(node: Node, binding: int = _UNION) -> str:
    """The expression with "|" for "or" and only the brackets it needs."""
    rule = node[0]
    if rule == "symbol":
        return node[1]
    if rule == "epsilon":
        return "\u03b5"
    if rule == "empty set":
        return "\u2205"
    if rule == "star":
        return render(node[1], _STAR) + "*"
    own = _UNION if rule == "union" else _CONCAT
    joined = ("|" if rule == "union" else "").join(render(child, own) for child in node[1:])
    return f"({joined})" if own < binding else joined


def matches(tree: Node, word: str) -> bool:
    """Read straight from what each operator means; used to check the NFA."""
    cache: Dict[Tuple[int, int], set] = {}

    def ends(node: Node, start: int) -> set:
        """Every position where a match of this node that begins at `start` can end."""
        key = (id(node), start)
        if key not in cache:
            rule = node[0]
            if rule == "symbol":
                found = {start + 1} if word[start:start + 1] == node[1] else set()
            elif rule == "epsilon":
                found = {start}
            elif rule == "empty set":
                found = set()
            elif rule == "union":
                found = ends(node[1], start) | ends(node[2], start)
            elif rule == "concatenation":
                found = {end for middle in ends(node[1], start) for end in ends(node[2], middle)}
            else:  # star
                found = {start}
                waiting = [start]
                while waiting:
                    for end in ends(node[1], waiting.pop()) - found:
                        found.add(end)
                        waiting.append(end)
            cache[key] = found
        return cache[key]

    return len(word) in ends(tree, 0)


def regex_to_nfa(text: str) -> dict:
    """The NFA, how the expression was read, and one step per part of it."""
    tree = parse(text)
    states: List[str] = []
    transitions: Dict[str, Dict[str, List[str]]] = {}
    alphabet: set = set()
    steps: List[dict] = []

    def state() -> str:
        if len(states) >= MAX_NFA_STATES:
            raise MachineError(f"This expression needs an NFA with more than {MAX_NFA_STATES} states.")
        states.append(f"q{len(states)}")
        return states[-1]

    def build(node: Node) -> Tuple[str, str]:
        """Add the part of the NFA for this node; return its start and accept states."""
        rule = node[0]
        parts = [] if rule == "symbol" else [build(child) for child in node[1:]]
        if rule == "concatenation":
            start, accept = parts[0][0], parts[1][1]
            added = [[parts[0][1], "", parts[1][0]]]
        else:
            start, accept = state(), state()
            if rule == "symbol":
                alphabet.add(node[1])
                added = [[start, node[1], accept]]
            elif rule == "epsilon":
                added = [[start, "", accept]]
            elif rule == "empty set":
                added = []
            elif rule == "union":
                added = [[start, "", inner] for inner, _ in parts] + [[end, "", accept] for _, end in parts]
            else:  # star
                (inner, end), = parts
                added = [[start, "", inner], [start, "", accept], [end, "", inner], [end, "", accept]]
        for source, symbol, target in added:
            transitions.setdefault(source, {}).setdefault(symbol, []).append(target)
        steps.append({"part": render(node), "rule": rule, "start": start, "accept": accept, "added": added})
        return start, accept

    start, accept = build(tree)
    if len(alphabet) > MAX_SYMBOLS:
        raise MachineError(f"Expressions with more than {MAX_SYMBOLS} symbols are not supported.")
    nfa = NFA(states=states, alphabet=sorted(alphabet), start_state=start,
              accept_states=[accept], transitions=transitions)
    return {
        "read_as": render(tree),
        "nfa": nfa,
        "steps": steps,
        "checked": check_same(lambda word: matches(tree, word), nfa.acceptor(), nfa.alphabet),
    }
