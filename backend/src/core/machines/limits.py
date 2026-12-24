"""
Limits and checks shared by the machine types.

Input over a limit is refused with a MachineError; nothing is ever cut short.
"""
import itertools
from typing import Callable, Dict, Iterator, Sequence

MAX_STATES = 30             # pushdown automata and Turing machines
MAX_NFA_STATES = 120        # room for the NFA of an ordinary expression
MAX_SYMBOLS = 36
MAX_NAME_LENGTH = 20
MAX_WORD_LENGTH = 200
MAX_DFA_STATES = 256

# An answer over these keeps its result and leaves out the long part, with a note.
MAX_LISTED_STATES = 50_000  # state names listed in the steps of a subset construction
MAX_PATH_SYMBOLS = 50_000   # stack symbols listed in a PDA run

# A conversion is compared with its input on every word up to this length,
# or up to a shorter one where that would be more words than CHECK_MAX_WORDS.
CHECK_MAX_LENGTH = 6
CHECK_MAX_WORDS = 2000


class MachineError(ValueError):
    """The input cannot be used. The message is safe to show."""


class ConversionError(RuntimeError):
    """A conversion failed its own check: a bug here, not a fault in the input."""


def bits(mask: int) -> Iterator[int]:
    """The positions of the bits that are set, lowest first."""
    while mask:
        lowest = mask & -mask
        yield lowest.bit_length() - 1
        mask ^= lowest


def check_names(names: Sequence[str], what: str, limit: int) -> None:
    if len(names) > limit:
        raise MachineError(f"At most {limit} {what}s are supported.")
    for name in names:
        if not name or len(name) > MAX_NAME_LENGTH or not name.isprintable():
            raise MachineError(f"A {what} name needs 1 to {MAX_NAME_LENGTH} printable characters.")
    if len(set(names)) != len(names):
        raise MachineError(f"The same {what} is listed twice.")


def check_symbols(symbols: Sequence[str], what: str = "symbol", limit: int = MAX_SYMBOLS) -> None:
    check_names(symbols, what, limit)
    if any(len(symbol) != 1 for symbol in symbols):
        raise MachineError(f"Each {what} must be exactly one character.")
    if "\u03b5" in symbols:
        raise MachineError('"\u03b5" cannot be a symbol: an empty string ("") means epsilon.')


def check_word(word: str, alphabet: Sequence[str]) -> None:
    if len(word) > MAX_WORD_LENGTH:
        raise MachineError(f"Words longer than {MAX_WORD_LENGTH} symbols are not supported.")
    for symbol in word:
        if symbol not in alphabet:
            raise MachineError(f"The symbol {ascii(symbol)} is not in the alphabet.")


def check_same(before: Callable, after: Callable, alphabet: Sequence[str],
               max_words: int = CHECK_MAX_WORDS) -> Dict[str, int]:
    """
    Compare two acceptance functions on short words, and raise if they differ.

    A function may answer None (undecided). Such a word is not compared: it is
    counted in "undecided", and "words" counts only those that were compared.
    """
    max_length, count = 0, 1
    while max_length < CHECK_MAX_LENGTH and count + len(alphabet) ** (max_length + 1) <= max_words:
        max_length += 1
        count += len(alphabet) ** max_length

    compared = undecided = 0
    for length in range(max_length + 1):
        for letters in itertools.product(alphabet, repeat=length):
            word = "".join(letters)
            expected, actual = before(word), after(word)
            if expected is None or actual is None:
                undecided += 1
                continue
            if expected != actual:
                raise ConversionError(f"The conversion changed the answer for {word!r}.")
            compared += 1
    report = {"max_length": max_length, "words": compared}
    if undecided:
        report["undecided"] = undecided
    return report

# Grammars and pushdown automata
MAX_VARIABLES = 30
MAX_RULES = 100
MAX_RULE_LENGTH = 10
MAX_STACK_SYMBOLS = 70      # enough for the PDA of the largest grammar
MAX_PDA_MOVES = 200
MAX_STEPS = 10_000          # PDA configurations followed, or Turing machine steps
MAX_STACK_HEIGHT = 250
# Stack cells built by one PDA search, or by a whole grammar-to-PDA check: each
# configuration built costs its stack height. The two limits above do not bound
# this, because many moves can lead to configurations already seen.
MAX_SEARCH_WORK = 4_000_000
MAX_PARSE_WORK = 3_000_000  # about a second to fill the table of spans
MAX_TREE_WORK = 2_000_000   # and less than that again to read a parse tree from it
MAX_TREE_NODES = 2000

# Smallest NFA: the search grows exponentially, so it is for small languages only.
MAX_MINIMAL_DFA = 12        # states of the smallest DFA, not counting the dead one
MAX_UNIVERSAL_STATES = 400  # states the smallest NFA can be chosen from
MAX_MINIMAL_WORK = 3_000_000  # about a second or two of searching
MAX_TIDY_WORK = 1_000_000     # for removing arrows from the answer

# Turing machines
MAX_TAPE_SYMBOLS = 50       # the input symbols, the blank and some markers
