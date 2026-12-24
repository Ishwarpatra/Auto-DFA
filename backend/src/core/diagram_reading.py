"""
From what a vision model saw in a picture to a DFA, by rule.

The model only lists what is drawn: the states, the start arrow, the double
circles and every arrow. Everything that decides the machine happens here, and
nothing is guessed or filled in. A picture that does not describe one DFA gives
a reason instead of a machine.
"""
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from .limits import MAX_ALPHABET
from .models import DFA

MAX_STATES = 30
MAX_NAME_LENGTH = 20
# The ways a picture, or a model reading it, writes "no symbol". Compared in lower case.
EPSILON_LABELS = {"", "ε", "ϵ", "ɛ", "λ", "eps", "epsilon", "lambda", "\\epsilon", "\\varepsilon"}
# Problems reported for one refused picture.
MAX_PROBLEMS = 20

MESSAGES = {
    "unreadable": "The diagram could not be read. Try a sharper picture with the whole diagram in it.",
    "not_a_diagram": "This does not look like the state diagram of an automaton.",
    "no_states": "No states were found.",
    "too_many_states": f"More than {MAX_STATES} states are not supported.",
    "too_many_symbols": f"More than {MAX_ALPHABET} symbols are not supported.",
    "bad_state_name": (
        f"A state name must be 1 to {MAX_NAME_LENGTH} plain letters, digits, punctuation marks or spaces."
    ),
    "duplicate_state": "Two states have the same name.",
    "unknown_state": "An arrow, the start arrow or an accepting mark names a state that is not in the diagram.",
    "no_start_arrow": "No start arrow was found.",
    "several_start_arrows": "More than one state has a start arrow. A DFA has one start state.",
    "no_arrows": "No arrows between states were found.",
    "arrow_without_label": "An arrow has no symbol.",
    "epsilon_arrow": "There is an epsilon arrow. Only DFAs can be read from a picture.",
    "bad_symbol": "A symbol must be one plain letter, digit or punctuation mark of the alphabet.",
    "two_arrows": "Two arrows for one symbol leave the same state, so this is not a DFA.",
    "missing_arrow": "No arrow for this symbol leaves this state, so such a string is rejected.",
}

Problem = Dict[str, str]
# (source, target, symbols on the arrow)
Edge = Tuple[str, str, List[str]]


def plain(text: str) -> str:
    """One spelling for characters that mean the same, such as fullwidth digits."""
    return unicodedata.normalize("NFKC", text).strip()


def is_visible(text: str) -> bool:
    """
    Only printable ASCII. Anything else may be invisible, look like another
    character, or stand for "nothing", and two states could look the same.
    """
    return all(" " <= character <= "~" for character in text)


def shown(text: str) -> str:
    """Text from the picture, safe to send back: other characters as their code."""
    codes = "".join(c if is_visible(c) else f"<U+{ord(c):04X}>" for c in text[:MAX_NAME_LENGTH])
    return codes[:MAX_NAME_LENGTH]


def problem(code: str, **where: str) -> Problem:
    """A problem with a fixed message. Text from the picture goes in the other fields only."""
    return {"code": code, "message": MESSAGES[code], **where}


class DiagramRefused(ValueError):
    """The picture does not give a DFA. The message and the problems are safe to show."""

    def __init__(self, problems: List[Problem]):
        self.problems = problems
        super().__init__(self.problems[0]["message"])


class Arrow(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)

    source: str = Field(alias="from")
    target: str = Field(alias="to")
    symbols: List[str]


class Reading(BaseModel):
    """What the model is asked to report. A reply of any other shape is not used."""

    model_config = ConfigDict(coerce_numbers_to_str=True)

    is_state_diagram: StrictBool
    states: List[str]
    start_states: List[str]
    accept_states: List[str]
    arrows: List[Arrow]


# The same shape, for services that can hold a model to a JSON schema.
_NAMES = {"type": "array", "items": {"type": "string"}}
READING_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "is_state_diagram": {"type": "boolean"},
        "states": _NAMES,
        "start_states": _NAMES,
        "accept_states": _NAMES,
        "arrows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"from": {"type": "string"}, "to": {"type": "string"}, "symbols": _NAMES},
                "required": ["from", "to", "symbols"],
            },
        },
    },
    "required": ["is_state_diagram", "states", "start_states", "accept_states", "arrows"],
}


def build_dfa(reading: Reading) -> DFA:
    """The DFA the reading describes, or DiagramRefused."""
    if not reading.is_state_diagram:
        raise DiagramRefused([problem("not_a_diagram")])
    # A label "0,1" is one arrow that reads either symbol.
    edges = [
        (arrow.source, arrow.target, [part for label in arrow.symbols for part in plain(label).split(",")])
        for arrow in reading.arrows
    ]
    return assemble(reading.states, reading.start_states, reading.accept_states, edges)


def assemble(
    states: List[str],
    starts: List[str],
    accepts: List[str],
    edges: List[Edge],
    alphabet: Optional[List[str]] = None,
) -> DFA:
    """
    The one set of checks a machine from a picture has to pass.

    The alphabet is the symbols on the arrows, unless one is given. Missing
    arrows are left missing.
    """
    states = [plain(name) for name in states]
    if not states:
        raise DiagramRefused([problem("no_states")])
    if len(states) > MAX_STATES:
        raise DiagramRefused([problem("too_many_states")])

    found: List[Problem] = []

    def report(code: str, **where: str) -> None:
        entry = problem(code, **{key: shown(value) for key, value in where.items()})
        # Capped here too: a long input must not make this search itself slow.
        if len(found) < MAX_PROBLEMS and entry not in found:
            found.append(entry)

    known = set(states)
    if any(not name or len(name) > MAX_NAME_LENGTH or not is_visible(name) for name in states):
        report("bad_state_name")
    if len(known) != len(states):
        report("duplicate_state")

    starts = sorted({plain(name) for name in starts})
    accepting = {plain(name) for name in accepts}
    if not starts:
        report("no_start_arrow")
    elif len(starts) > 1:
        report("several_start_arrows")
    for name in [*starts, *sorted(accepting)]:
        if name not in known:
            report("unknown_state", state=name)

    def is_symbol(symbol: str) -> bool:
        if symbol.lower() in EPSILON_LABELS:
            report("epsilon_arrow")
        elif len(symbol) != 1 or not is_visible(symbol):
            report("bad_symbol", symbol=symbol)
        else:
            return True
        return False

    declared = None
    if alphabet is not None:
        declared = {symbol for symbol in (plain(s) for s in alphabet) if is_symbol(symbol)}

    if not edges:
        report("no_arrows")
    transitions: Dict[str, Dict[str, str]] = {name: {} for name in states}
    used = set()
    for source, target, symbols in edges:
        source, target = plain(source), plain(target)
        for name in (source, target):
            if name not in known:
                report("unknown_state", state=name)
        if not symbols:
            report("arrow_without_label")
        for symbol in (plain(s) for s in symbols):
            if not is_symbol(symbol):
                continue
            if declared is not None and symbol not in declared:
                report("bad_symbol", symbol=symbol)
                continue
            used.add(symbol)
            leaving = transitions.setdefault(source, {})
            # Also when both arrows go to the same state: one of them was misread.
            if symbol in leaving:
                report("two_arrows", state=source, symbol=symbol)
            leaving[symbol] = target

    symbols_in_use = sorted(used if declared is None else declared)
    if len(symbols_in_use) > MAX_ALPHABET:
        report("too_many_symbols")
    if found:
        raise DiagramRefused(found)
    return DFA(
        states=states,
        alphabet=symbols_in_use,
        transitions=transitions,
        start_state=starts[0],
        accept_states=[name for name in states if name in accepting],
    )


def check_machine(
    states: List[str],
    alphabet: List[str],
    start_state: str,
    accept_states: List[str],
    transitions: Dict[str, Dict[str, str]],
) -> DFA:
    """A machine the user edited, held to the same checks as a reading."""
    edges = [
        (source, target, [symbol])
        for source, row in transitions.items()
        for symbol, target in row.items()
    ]
    return assemble(states, [start_state], accept_states, edges, alphabet)


def missing_arrows(dfa: DFA) -> List[Problem]:
    """Every (state, symbol) with no arrow. Such a string is rejected."""
    return [
        problem("missing_arrow", state=state, symbol=symbol)
        for state in dfa.states
        for symbol in dfa.alphabet
        if symbol not in dfa.transitions.get(state, {})
    ]


def example_strings(dfa: DFA, how_many: int = 5) -> Dict[str, List[str]]:
    """
    The shortest strings the DFA accepts and rejects, in shortlex order.

    Found on the machine itself, so it stays quick for large alphabets. A DFA
    that accepts anything accepts a string no longer than its number of states,
    so an empty list means there is none.
    """
    symbols = sorted(dfa.alphabet)
    accepting = set(dfa.accept_states)
    states = [*dfa.states, None]  # None: an arrow was missing, so the string is lost

    def step(state: Optional[str], symbol: str) -> Optional[str]:
        return None if state is None else dfa.transitions.get(state, {}).get(symbol)

    def shortest(accepted: bool) -> List[str]:
        # reach[n]: the states from which some string of n symbols ends as wanted
        reach = [{state for state in states if (state in accepting) == accepted}]
        found: List[str] = []
        for length in range(2 * len(dfa.states) + 3):
            if length:
                reach.append({s for s in states if any(step(s, a) in reach[-1] for a in symbols)})
            # Depth first in symbol order, only along paths that do end as wanted.
            waiting: List[Tuple[Optional[str], str]] = []
            if dfa.start_state in reach[length]:
                waiting.append((dfa.start_state, ""))
            while waiting and len(found) < how_many:
                state, word = waiting.pop()
                if len(word) == length:
                    found.append(word)
                    continue
                for symbol in reversed(symbols):
                    following = step(state, symbol)
                    if following in reach[length - len(word) - 1]:
                        waiting.append((following, word + symbol))
        return found

    return {"accepted": shortest(True), "rejected": shortest(False)}


IMAGE_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)


def image_type(data: bytes) -> Optional[str]:
    """PNG, JPEG or WEBP, judged by the first bytes of the file. None for anything else."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((mime for signature, mime in IMAGE_SIGNATURES if data.startswith(signature)), None)
