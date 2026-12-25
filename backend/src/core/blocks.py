"""
Blocks in order: "one or more a followed by any number of b".

A block is a word repeated: at least `low` times, at most `high` (None for no limit),
and `low` plus a multiple of `step`. A spec keeps them as "word:low:high:step,...".

This module reads such sentences and follows a string through the blocks. The
builder in dfa_builders.py does not use that stepping, so that the validator,
which does, checks it independently.
"""
import re
from typing import Any, List, NamedTuple, Optional, Tuple

MAX_BLOCKS = 12


class Block(NamedTuple):
    word: str
    low: int
    high: Optional[int]
    step: int = 1


def encode(blocks: List[Block]) -> str:
    return ",".join(f"{b.word}:{b.low}:{'' if b.high is None else b.high}:{b.step}" for b in blocks)


def decode(target: str) -> List[Block]:
    """Raises ValueError for anything encode() cannot have written."""
    blocks = []
    for part in target.split(","):
        word, low, high, step = part.split(":")
        block = Block(word, int(low), int(high) if high else None, int(step))
        if (not word.isalnum() or block.low < 0 or block.step < 1
                or (block.high is not None and block.high < max(block.low, 1))):
            raise ValueError(f"Not a block: {part!r}")
        blocks.append(block)
    return blocks


def expanded_length(blocks: List[Block]) -> int:
    """How many symbols the builder writes out, one node each."""
    return sum(len(b.word) * (b.high if b.high is not None else b.low + b.step) for b in blocks)


# ---------------------------------------------------------------------------
# Following a string
# ---------------------------------------------------------------------------

# A place is (block, whole copies of its word read, symbols of the next copy).
Place = Tuple[int, int, int]


def _done(block: Block, copies: int) -> bool:
    return (copies >= block.low and (block.high is None or copies <= block.high)
            and (copies - block.low) % block.step == 0)


def _close(blocks: List[Block], places) -> frozenset:
    """Add the places reached by leaving a finished block."""
    found = set(places)
    waiting = list(found)
    while waiting:
        i, copies, part = waiting.pop()
        if i < len(blocks) and part == 0 and _done(blocks[i], copies) and (i + 1, 0, 0) not in found:
            found.add((i + 1, 0, 0))
            waiting.append((i + 1, 0, 0))
    return frozenset(found)


def start(blocks: List[Block]) -> frozenset:
    return _close(blocks, [(0, 0, 0)])


def step(blocks: List[Block], places: frozenset, symbol: str) -> frozenset:
    after = []
    for i, copies, part in places:
        if i == len(blocks):
            continue
        block = blocks[i]
        if (block.high is not None and copies >= block.high) or block.word[part] != symbol:
            continue
        if part + 1 < len(block.word):
            after.append((i, copies, part + 1))
            continue
        copies += 1
        # without a limit only the remainder matters once `low` is reached
        if block.high is None and copies >= block.low + block.step:
            copies -= block.step
        after.append((i, copies, 0))
    return _close(blocks, after)


def accepts(blocks: List[Block], places: frozenset) -> bool:
    return (len(blocks), 0, 0) in places


# ---------------------------------------------------------------------------
# Words for a block
# ---------------------------------------------------------------------------

def phrase(block: Block) -> str:
    word, low, high, every = block
    one = f'"{word}"' if len(word) == 1 else f'copy of "{word}"'
    many = f'"{word}"s' if len(word) == 1 else f'copies of "{word}"'
    if every == 2 and high is None and low < 2:
        return f"an {'odd' if low else 'even'} number of {many}"
    if high is None and every == 1:
        return f"any number of {many}" if low == 0 else f"one or more {many}" if low == 1 else f"at least {low} {many}"
    if low == high:
        return f'"{word}"' if low == 1 else f"exactly {low} {many}"
    if low == 0 and every == 1:
        return f"at most {high} {one if high == 1 else many}"
    return f"between {low} and {high} {many}"


# ---------------------------------------------------------------------------
# Reading a sentence
# ---------------------------------------------------------------------------

_NUMBERS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten".split())}
_N = rf"(?:\d+|{'|'.join(_NUMBERS)})"
_WORD = r"(?:\u00a7\d+\u00a7|zeroe?(?=s)|one(?=s)|[0-9]+|[abc]+|[a-z])"
# (words, low, high, step); "N" stands for the number written
_QUANTITIES: List[Tuple[str, Any, Any, int]] = [
    (r"(?:any number of|(?:zero|0) or more)", 0, None, 1),
    (r"(?:one|1) or more", 1, None, 1),
    (rf"(?:at least (?P<N>{_N})|(?P<M>{_N}) or more)", "N", None, 1),
    (rf"(?:(?:at most|up to) (?P<N>{_N})|(?P<M>{_N}) or (?:fewer|less))", 0, "N", 1),
    (rf"exactly (?P<N>{_N})", "N", "N", 1),
    (r"an even number of", 0, None, 2),
    (r"an odd number of", 1, None, 2),
    (r"(?:an|a single|a|one)", 1, 1, 1),
]
_SUBJECT = (r"(?:(?:(?:all|the) )?(?P<base>binary )?(?:strings|words) "
            r"(?:(?:(?:that|which) (?:are |consist of )?)|of the form |consisting of |made (?:up )?of )?"
            r"|(?:a |any )?(?:string|word) (?:of the form|consisting of|made (?:up )?of) )?")
_THEN = r",? (?:and )?(?:then|(?:is |are )?followed by) "
_TAIL = r",? (?:with|and|where|such that|having|of|whose) "
_IN_ORDER = (r"(?:(?:all )?(?:the )?(?:strings|words) )?(?:where |in which )?(?:the )?(?:digits|symbols|letters) "
             r"(?:are |appear |occur )?in (?:a )?non[- ]?decreasing order")


class Shape(NamedTuple):
    alternatives: List[List[Block]]     # any one of these; empty for "in non-decreasing order"
    tail: str                           # further conditions, still to be read
    binary: bool


def _number(text: str) -> int:
    return _NUMBERS[text.lower()] if text.lower() in _NUMBERS else int(text)


def _block(text: str, at: int, quoted: List[str]) -> Optional[Tuple[Block, bool, int]]:
    """The block at this place: it, whether an amount was stated, and where it ends."""
    for words, low, high, every in _QUANTITIES + [("", 1, 1, 1)]:
        # "as" is the plural of a, left by taking the apostrophe out of "a's"
        found = re.compile(rf"(?:{words}{' ' if words else ''})(?P<word>{_WORD})(?P<plural>'?s)?(?![\w\u00a7])",
                           re.I).match(text, at)
        if not found:
            continue
        written = found["word"]
        if written.startswith("\u00a7"):
            word = quoted[int(written[1:-1])]
        else:
            word = {"zero": "0", "zeroe": "0", "one": "1"}.get(written.lower(), written)
        amount = found.groupdict().get("N") or found.groupdict().get("M")
        number = _number(amount) if amount else 0
        least = number if low == "N" else int(low)
        most = number if high == "N" else None if high is None else int(high)
        stated = bool(words) and not (least == most == 1)
        if not words and found["plural"]:           # "a's followed by b's"
            least, most, stated = 0, None, True
        return Block(word, least, most, every), stated, found.end()
    return None


def read(text: str, quoted: List[str]) -> Optional[Shape]:
    """
    The blocks a sentence describes, or None when it is not clearly such a sentence.

    It must be blocks from its first word, joined by "followed by" or "then", with at
    least one amount stated; alternatives are separated by ", or". Anything else is
    left to the ordinary rules.
    """
    if re.fullmatch(_IN_ORDER, text, re.I):
        return Shape([], "", False)
    subject = re.match(_SUBJECT, text, re.I)
    at = subject.end() if subject else 0
    alternatives: List[List[Block]] = []
    clear = stated_any = False
    while True:
        only = re.compile(r"(?:only )?the (?:single )?(?:string|word) ", re.I).match(text, at)
        found = _block(text, only.end() if only else at, quoted)
        if not found:
            return None
        block, stated, at = found
        blocks = [block]
        while True:
            joined = re.compile(_THEN, re.I).match(text, at)
            found = _block(text, joined.end(), quoted) if joined else None
            if not found:
                break
            block, more, at = found
            blocks.append(block)
            stated = stated or more
        # a lone word in a list of alternatives says nothing about how far the "or" reaches
        if not only and len(blocks) == 1 and not stated:
            return None
        clear = clear or bool(only) or len(blocks) > 1
        stated_any = stated_any or stated
        alternatives.append(blocks)
        other = re.compile(r", or ", re.I).match(text, at)
        if not other:
            break
        at = other.end()
    tail = text[at:]
    if not clear or not stated_any or (tail and not re.match(_TAIL, tail, re.I)):
        return None
    return Shape(alternatives, tail, bool(subject and subject["base"]))
