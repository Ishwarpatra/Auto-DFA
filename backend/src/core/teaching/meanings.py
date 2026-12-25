"""
What a machine has to remember, said in words.

For each kind of condition there is a tracker: a small machine, written here and
sharing nothing with the DFA builders, whose states are facts about the string
read so far. explain.py runs it beside a finished DFA to find which facts are
true in each DFA state.
"""
from typing import Any, Callable, Dict, Hashable, Iterable, List, NamedTuple, Optional, Tuple

from .. import blocks, counts
from ..models import LogicSpec
from ..validator import DeterministicValidator

# Longest list of beginnings written out in a fact ('"0", "01" or "011"').
_MAX_LISTED = 3


Sentences = Tuple[str, ...]


class Tracker(NamedTuple):
    start: Hashable
    step: Callable[[Any, str], Any]
    accepts: Callable[[Any], bool]
    facts: Callable[[Any], Sentences]               # each true of every string that reaches the state
    reason: Callable[[Any, str, Any], Optional[str]]  # why reading a symbol leads there
    remember: Sentences


class _Count(str):
    """A sentence giving a number, or a lower bound for it, about one count."""
    what: str
    low: int
    exact: bool

    def __new__(cls, text: str, what: str, low: int, exact: bool = False) -> "_Count":
        sentence = super().__new__(cls, text)
        sentence.what, sentence.low, sentence.exact = what, low, exact
        return sentence


def _tightest(sentences: Iterable[str]) -> Sentences:
    """Each sentence once, and of several about one count only the one that says most."""
    listed = list(sentences)
    best: Dict[str, _Count] = {}
    for sentence in listed:
        if isinstance(sentence, _Count):
            known = best.get(sentence.what)
            if known is None or (sentence.exact, sentence.low) > (known.exact, known.low):
                best[sentence.what] = sentence
    return tuple(dict.fromkeys(s for s in listed if not isinstance(s, _Count) or s == best[s.what]))


def show(word: str) -> str:
    """A string as a student reads it; the empty string is written as epsilon."""
    return f'"{word}"' if word else "\u03b5"


def _either(words: List[str]) -> str:
    shown = [show(word) for word in words]
    return shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + " or " + shown[-1]


def _count(number: int, symbol: Optional[str]) -> str:
    if symbol is None:
        return f"{number} symbol" + ("" if number == 1 else "s")
    return f'{number} "{symbol}"' + ("" if number == 1 else "s")


def _overlap(text: str, pattern: str) -> int:
    """Length of the longest ending of text that is a beginning of pattern."""
    for size in range(min(len(text), len(pattern)), 0, -1):
        if text.endswith(pattern[:size]):
            return size
    return 0


def _contains(pattern: str, wanted: bool) -> Tracker:
    m, shown = len(pattern), show(pattern)

    def step(state, symbol):
        return m if state == m else _overlap(pattern[:state] + symbol, pattern)

    def fact(state):
        if state == m:
            return f"{shown} has appeared."
        if state == 0:
            if m == 1:
                return f"No {shown} yet."
            if m - 1 <= _MAX_LISTED:
                return f"No {shown} yet, and the string read does not end with " \
                       f"{_either([pattern[:k] for k in range(1, m)])}."
            return f"No {shown} yet, and no ending of the string read is a beginning of {shown}."
        start = show(pattern[:state])
        if m == 2:
            return f"No {shown} yet, and the last symbol is {start}."
        if state == m - 1:
            return f"No {shown} yet, and the string read ends with {start}."
        return f"No {shown} yet, and {start} is the longest beginning of {shown} that the string read ends with."

    def reason(before, symbol, after):
        if before == m:
            return f"{shown} has already appeared, and reading more cannot change that."
        if after == m:
            return f"This completes {shown}."
        if after == 0:
            return f"This does not help to form {shown}."
        start = show(pattern[:after])
        if after > before:
            return f"The string read now ends with {start}, which may be the start of {shown}."
        return f"The ending {start} can still be the start of {shown}."

    return Tracker(0, step, lambda s: (s == m) == wanted, lambda s: (fact(s),), reason,
                   (f"Whether {shown} has appeared, and if not, how much of it the string read ends with.",))


def _ends_with(pattern: str, wanted: bool) -> Tracker:
    m, shown = len(pattern), show(pattern)

    def step(state, symbol):
        return _overlap(pattern[:state] + symbol, pattern)

    def fact(state):
        if state == m:
            return f"The last symbol is {shown}." if m == 1 else f"The string read ends with {shown}."
        if state == 0:
            if m <= _MAX_LISTED:
                return f"The string read does not end with {_either([pattern[:k] for k in range(1, m + 1)])}."
            return f"No ending of the string read is a beginning of {shown}."
        start = show(pattern[:state])
        if m == 2:
            return f"The string read ends with {start} but not with {shown}."
        return f"{start} is the longest beginning of {shown} that the string read ends with."

    def reason(before, symbol, after):
        if after == m:
            return f"The string read now ends with {shown}."
        if after == 0:
            return f"Now no ending of the string read is a beginning of {shown}."
        return f"The string read now ends with {show(pattern[:after])}, which may be the start of {shown}."

    return Tracker(0, step, lambda s: (s == m) == wanted, lambda s: (fact(s),), reason,
                   (f"How much of {shown} the string read ends with.",))


def _starts_with(pattern: str, wanted: bool) -> Tracker:
    m, shown = len(pattern), show(pattern)
    failed = -1

    def step(state, symbol):
        if state in (m, failed):
            return state
        return state + 1 if symbol == pattern[state] else failed

    def fact(state):
        if state == m:
            return f"The string starts with {shown}."
        if state == failed:
            return f"The string does not start with {shown}, and reading more cannot change that."
        if state == 0:
            return "Nothing has been read yet."
        return f"The string read is exactly {show(pattern[:state])}, the beginning of {shown}."

    def reason(before, symbol, after):
        if before == m:
            return "The start is already right, so the rest does not matter."
        if before == failed:
            return "The start is already wrong, so nothing read later can repair it."
        if after == failed:
            return f'"{symbol}" is not the next symbol of {shown}, so the string does not start with it.'
        if after == m:
            return f"This completes the beginning {shown}."
        return f'"{symbol}" is the next symbol of {shown}.'

    return Tracker(0, step, lambda s: (s == m) == wanted, lambda s: (fact(s),), reason,
                   (f"Whether the string still matches the beginning {shown}.",))


def _counter(cap: int, symbol: Optional[str], accepts: Callable[[int], bool], at_cap: str) -> Tracker:
    """Counts the symbols read (symbol None) or one of them, and stops at cap."""
    def step(state, read):
        return min(state + 1, cap) if symbol in (None, read) else state

    what = "symbols" if symbol is None else f'"{symbol}"s'

    def fact(state):
        if state == cap:
            return _Count(at_cap, what, cap)
        return _Count(f"Exactly {_count(state, symbol)} read.", what, state, exact=True)

    def reason(before, read, after):
        if symbol is not None and read != symbol:
            return f'"{read}" is not "{symbol}", so the count does not change.'
        if before == cap:
            return "The count is already past what matters, so it does not change."
        return "One more symbol has been read." if symbol is None else f'One more "{symbol}" has been read.'

    remember = _Count(f"How many {what} have been read, counting no further than {cap}.", f"counting {what}", cap)
    return Tracker(0, step, accepts, lambda s: (fact(s),), reason, (remember,))


def _modulo(k: int, r: int, symbol: Optional[str]) -> Tracker:
    """The number of symbols read (symbol None), or of one of them, modulo k."""
    what = "symbols" if symbol is None else f'"{symbol}"s'

    def step(state, read):
        return (state + 1) % k if symbol in (None, read) else state

    def fact(state):
        if k == 2:
            return f"An {'odd' if state else 'even'} number of {what} has been read."
        return f"The number of {what} read leaves remainder {state} when divided by {k}."

    def reason(before, read, after):
        if symbol is not None and read != symbol:
            return f'"{read}" is not "{symbol}", so the count does not change.'
        return "One more symbol has been read." if symbol is None else f'One more "{symbol}" has been read.'

    remember = (f"Whether the number of {what} read is even or odd." if k == 2
                else f"The remainder of the number of {what} read when divided by {k}.")
    return Tracker(0, step, lambda s: s == r, lambda s: (fact(s),), reason, (remember,))


def _value(alphabet: List[str], k: int, wanted: bool, r: int = 0) -> Tracker:
    """The string read as a number, modulo k. The empty string counts as 0."""
    base, digit = DeterministicValidator._radix(alphabet)
    named = {2: "binary", 10: "decimal"}.get(base, f"base-{base}")

    def step(state, symbol):
        return (state * base + digit[symbol]) % k

    def fact(state):
        return f"Read as a {named} number, the string so far leaves remainder {state} when divided by {k}."

    def reason(before, symbol, after):
        return (f'Appending "{symbol}" turns the value v into {base}v + {digit[symbol]}, '
                f"so the remainder goes from {before} to {after}.")

    return Tracker(0, step, lambda s: (s == r) == wanted, lambda s: (fact(s),), reason,
                   (f"The remainder of the number read so far when divided by {k}.",))


def _product(wanted_even: bool) -> Tracker:
    def step(state, symbol):
        return state or int(symbol) % 2 == 0

    def fact(state):
        return "An even digit has been read." if state else "No even digit has been read."

    def reason(before, symbol, after):
        if int(symbol) % 2 == 0:
            return f'"{symbol}" is an even digit, so the product is even from now on.'
        return f'"{symbol}" is odd, so whether the product is even does not change.'

    return Tracker(False, step, lambda s: s == wanted_even, lambda s: (fact(s),), reason,
                   ("Whether an even digit has been read.",))


def _short_palindrome(n: int) -> Tracker:
    """state: the word so far, or None once it is over the limit."""
    def step(state, symbol):
        return None if state is None or len(state) == n else state + symbol

    def fact(state):
        if state is None:
            return f"More than {_count(n, None)} read."
        return f'"{state}" has been read.' if state else "Nothing has been read."

    def reason(before, symbol, after):
        if after is None:
            return f"The string is now longer than {_count(n, None)}, so no continuation can be accepted."
        return f'The string read is now "{after}".'

    return Tracker("", step, lambda s: s is not None and s == s[::-1], lambda s: (fact(s),), reason,
                   (f"The symbols read so far, while there are no more than {n}.",))


def _blocks(parts: List[blocks.Block]) -> Tracker:
    """state: every place in the blocks that the string read so far can be at."""
    shape = ", then ".join(blocks.phrase(block) for block in parts)

    def read(i: int, copies: int, part: int) -> str:
        block = parts[i]
        if block.low == block.high == 1:
            return f'"{block.word[:part]}" of "{block.word}" read' if part else f'"{block.word}" is next'
        if block.high is None and copies >= block.low:
            if block.step == 1:
                count = f"at least {copies}" if copies else "any number"
            elif block.low >= block.step:
                count = f"{copies} plus a multiple of {block.step}"
            else:
                count = f"an {'odd' if copies % 2 else 'even'} number"
        else:
            count = str(copies) if copies else "none"
        partly = f' and "{block.word[:part]}" of the next' if part else ""
        return f"in the block of {blocks.phrase(block)}, {count} read so far{partly}"

    def fact(state):
        # every sentence names its shape, so that two alternatives can be told apart
        if not state:
            return f"This can no longer be {shape}."
        # a block read to its limit has been left behind
        places = "; or ".join(read(i, copies, part) for i, copies, part in sorted(state)
                             if i < len(parts) and (parts[i].high is None or copies < parts[i].high))
        whole = f"This is {shape}." if blocks.accepts(parts, state) else f"This can still become {shape}:"
        if not places:
            return whole
        return f"{whole} It can go on: {places}." if blocks.accepts(parts, state) else f"{whole} {places}."

    def reason(before, symbol, after):
        if not after:
            return f'No part of the pattern can take "{symbol}" here.' if before else None
        return f'"{symbol}" keeps the string within the pattern.'

    return Tracker(blocks.start(parts), lambda s, c: blocks.step(parts, s, c), lambda s: blocks.accepts(parts, s),
                   lambda s: (fact(s),), reason,
                   ("Which part of the pattern the string is in, and how much of that part has been read.",))


def _same_ends() -> Tracker:
    """state: nothing read yet, or the first symbol and the latest one."""
    def step(state, symbol):
        return (symbol, symbol) if state is None else (state[0], symbol)

    def fact(state):
        if state is None:
            return "Nothing has been read."
        same = "the same" if state[0] == state[1] else "different"
        return f'The first symbol is "{state[0]}" and the last one is {same}.'

    def reason(before, symbol, after):
        if before is None:
            return f'"{symbol}" is the first symbol, and so far also the last.'
        same = "matches" if symbol == after[0] else "differs from"
        return f'The last symbol is now "{symbol}", which {same} the first.'

    return Tracker(None, step, lambda s: s is not None and s[0] == s[1], lambda s: (fact(s),), reason,
                   ("The first symbol, and whether the last one matches it.",))


def _symbol_at(n: int, symbol: str) -> Tracker:
    """state: how many symbols have been read, or True/False once the n-th has."""
    def step(state, read):
        if isinstance(state, bool):
            return state
        return (read == symbol) if state == n - 1 else state + 1

    def fact(state):
        if isinstance(state, bool):
            return f'Symbol number {n} is {"" if state else "not "}"{symbol}".'
        return f"Exactly {_count(state, None)} read."

    def reason(before, read, after):
        if isinstance(before, bool):
            return f"Symbol number {n} has been read, and nothing later changes it."
        if isinstance(after, bool):
            return f'This is symbol number {n}, and it is {"" if after else "not "}"{symbol}".'
        return "One more symbol has been read."

    return Tracker(0, step, lambda s: s is True, lambda s: (fact(s),), reason,
                   (f'Whether symbol number {n} is "{symbol}", or how far the string is from it.',))


def _symbol_from_end(n: int, symbol: str) -> Tracker:
    """state: for each of the last n symbols (oldest first), whether it was the one asked about."""
    def step(state, read):
        return (state + (read == symbol,))[-n:]

    def fact(state):
        places = [str(len(state) - i) for i, hit in enumerate(state) if hit]
        short = f" Only {_count(len(state), None)} read." if len(state) < n else ""
        if not places:
            return f'None of the last {n} symbols is "{symbol}".' + short
        return f'"{symbol}" is at position {", ".join(places)} from the end.' + short

    def reason(before, read, after):
        return f'"{read}" is now the last symbol, and every earlier one moves one place back.'

    return Tracker((), step, lambda s: len(s) == n and s[0], lambda s: (fact(s),), reason,
                   (f'Which of the last {n} symbols were "{symbol}".',))


def _occurrences(pattern: str, n: int, at_least: bool) -> Tracker:
    """state: (the ending that may begin the next occurrence, occurrences counted up to n + 1)."""
    shown = show(pattern)

    def longest(text):
        return next((text[-size:] for size in range(min(len(text), len(pattern) - 1), 0, -1)
                     if text.endswith(pattern[:size])), "")

    def step(state, symbol):
        text = state[0] + symbol
        return longest(text), min(n + 1, state[1] + text.endswith(pattern))

    def fact(state):
        times = f"more than {n}" if state[1] > n else str(state[1])
        tail = f" The string read ends with {show(state[0])}." if state[0] else ""
        return f"{shown} has appeared {times} times.{tail}"

    def reason(before, symbol, after):
        if after[1] > before[1]:
            return f"This completes another occurrence of {shown}."
        return f"No new occurrence of {shown} ends here."

    return Tracker(("", 0), step, lambda s: s[1] >= n if at_least else s[1] <= n, lambda s: (fact(s),), reason,
                   (f"How many times {shown} has appeared, and how much of it the string read ends with.",))


def _followed_by(first: str, then: str) -> Tracker:
    """state: the longest ending that may still grow into first + then, or None once one failed."""
    whole, shown, after = first + then, show(first), show(then)

    def pending(text):
        return any(text.startswith(first, i) for i in range(len(text)))

    def step(state, symbol):
        if state is None:
            return None
        text = state + symbol
        for i in range(len(text)):
            if text.startswith(first, i) and not then.startswith(text[i + len(first):][:len(then)]):
                return None
        return next((text[-size:] for size in range(min(len(text), len(whole) - 1), 0, -1)
                     if text.endswith(whole[:size])), "")

    def fact(state):
        if state is None:
            return f"Some {shown} was not followed by {after}."
        if pending(state):
            return f"{shown} has appeared and {after} has not yet followed it in full."
        return f"Every {shown} read so far is followed by {after}."

    def reason(before, symbol, following):
        if before is None:
            return "This has already failed, and reading more cannot change that."
        if following is None:
            return f'"{symbol}" is not what has to follow {shown}.'
        return fact(following)

    return Tracker("", step, lambda s: s is not None and not pending(s), lambda s: (fact(s),), reason,
                   (f"Whether a {shown} is still waiting for {after}, or one has already failed.",))


def _not_before(first: str, second: str) -> Tracker:
    """state: 0 no first symbol yet, 1 seen, 2 the second symbol came after it."""
    a, b = show(first), show(second)

    def step(state, symbol):
        if state == 2 or (state == 1 and symbol == second):
            return 2
        return 1 if symbol == first else state

    def fact(state):
        return (f"No {a} has been read.", f"{a} has been read, so no {b} may follow.",
                f"A {b} came after a {a}.")[state]

    def reason(before, symbol, after):
        return fact(after)

    return Tracker(0, step, lambda s: s != 2, lambda s: (fact(s),), reason,
                   (f"Whether {a} has appeared, and whether {b} came after it.",))


def _value_bound(alphabet: List[str], bound: int, at_least: bool) -> Tracker:
    """The string read as a number, counted no further than bound + 1."""
    base, digit = DeterministicValidator._radix(alphabet)
    wanted = "at least" if at_least else "at most"

    def step(value, symbol):
        return min(bound + 1, value * base + digit[symbol])

    def fact(value):
        return (f"The number read is more than {bound}." if value > bound
                else f"The number read so far is {value}.")

    def reason(before, symbol, after):
        return (f'Appending "{symbol}" turns the value v into {base}v + {digit[symbol]}; '
                f"values above {bound} are all alike.")

    return Tracker(0, step, lambda v: v >= bound if at_least else v <= bound, lambda s: (fact(s),), reason,
                   (f"The value of the number read, enough to tell whether it is {wanted} {bound}.",))


def _count_difference(first: str, second: str, k: int) -> Tracker:
    a, b = show(first), show(second)

    def step(state, symbol):
        return (state + (symbol == first) - (symbol == second)) % k

    def fact(state):
        return f"The number of {a}s minus the number of {b}s leaves remainder {state} when divided by {k}."

    def reason(before, symbol, after):
        if symbol == first:
            return "The difference goes up by one."
        if symbol == second:
            return "The difference goes down by one."
        return "This symbol is not counted."

    return Tracker(0, step, lambda s: s == 0, lambda s: (fact(s),), reason,
                   (f"The difference of the two counts, modulo {k}.",))


def _digit_sum(alphabet: List[str], k: int, r: int) -> Tracker:
    digit = DeterministicValidator._digits(alphabet)

    def step(state, symbol):
        return (state + digit[symbol]) % k

    def fact(state):
        return f"The sum of the digits read leaves remainder {state} when divided by {k}."

    def reason(before, symbol, after):
        return f"Adding {digit[symbol]} takes the remainder from {before} to {after}."

    return Tracker(0, step, lambda s: s == r, lambda s: (fact(s),), reason,
                   (f"The sum of the digits, modulo {k}.",))


def _same_affixes(k: int, least: int) -> Tracker:
    """state: (the first k symbols so far, the latest k, the length up to least)."""
    def step(state, symbol):
        head, tail, length = state
        return head if len(head) == k else head + symbol, (tail + symbol)[-k:], min(least, length + 1)

    def fact(state):
        head, tail, length = state
        if len(head) < k:
            return f'"{head}" has been read.' if head else "Nothing has been read."
        same = "which is the same" if head == tail else "which differs"
        short = f" Only {_count(length, None)} read." if length < least else ""
        first = f"first symbol is" if k == 1 else f"first {k} symbols are"
        last = "last is" if k == 1 else f"last {k} are"
        return f'The {first} "{head}" and the {last} "{tail}", {same}.{short}'

    def reason(before, symbol, after):
        if len(before[0]) < k:
            return f'"{symbol}" is one of the first {k} symbols.'
        return f'The last {k} symbols are now "{after[1]}".'

    return Tracker(("", "", 0), step, lambda s: s[2] >= least and s[0] == s[1], lambda s: (fact(s),), reason,
                   (f"The first {k} symbols, and the last {k} read.",))


def _occurs_within(pattern: str, before: int, after: int) -> Tracker:
    """state: (symbols read up to before + len, the ending that may grow, symbols since a usable occurrence)."""
    size, shown = len(pattern), show(pattern)

    def step(state, symbol):
        read, ending, since = state
        read = min(before + size, read + 1)
        text = ending + symbol
        if text.endswith(pattern) and read == before + size:
            since = 0
        elif since is not None:
            since = since + 1 if since < after else None
        grown = next((text[-n:] for n in range(min(len(text), size - 1), 0, -1) if text.endswith(pattern[:n])), "")
        return read, grown, since

    def fact(state):
        read, ending, since = state
        if since is not None:
            found = (f"A {shown} with at least {_count(before, None)} before it ended "
                     f"{_count(since, None)} ago; at most {after} may follow it.")
        else:
            found = f"No {shown} with at least {_count(before, None)} before it and few enough after it."
        length = f" Only {_count(read, None)} read." if read < before + size else ""
        tail = f" The string read ends with {show(ending)}." if ending else ""
        return found + length + tail

    def reason(prior, symbol, state):
        if state[2] == 0:
            return f"This completes a {shown} far enough from the start."
        return f'"{symbol}" moves every earlier occurrence one place further back.'

    return Tracker((0, "", None), step, lambda s: s[2] is not None, lambda s: (fact(s),), reason,
                   (f"Where the last usable {shown} ended, and how much of the next one has been read.",))


def _compare(comparison: counts.Comparison) -> Tracker:
    """state: the remainder of each side so far."""
    sides = [side for side in (comparison.left, comparison.right) if side]
    weights = [dict(side.weights) for side in sides]

    def step(state, symbol):
        return tuple((state[i] + weights[i].get(symbol, 0)) % side.modulus for i, side in enumerate(sides))

    def accepts(state):
        return counts.holds(comparison, state[0], state[1] if comparison.right else comparison.number)

    def fact(value, side):
        if side.modulus == 2:
            return f"The {counts.expression(side)} read is {'odd' if value else 'even'}."
        return f"The {counts.expression(side)} read leaves remainder {value} when divided by {side.modulus}."

    def reason(before, symbol, after):
        if after == before:
            return f'"{symbol}" does not change what has to be remembered.'
        return f'Reading "{symbol}" changes a remainder.'

    remember = tuple(f"The remainder of the {counts.expression(side)} read when divided by {side.modulus}."
                     for side in sides)
    return Tracker((0,) * len(sides), step, accepts, lambda s: tuple(fact(v, side) for v, side in zip(s, sides)),
                   reason, remember)


def _combined(kind: str, parts: List[Tracker]) -> Tracker:
    if not parts:
        raise ValueError(f"{kind} without conditions")

    def accepts(state):
        verdicts = [part.accepts(s) for part, s in zip(parts, state)]
        if kind == "NOT":
            return not verdicts[0]
        return all(verdicts) if kind == "AND" else any(verdicts)

    return Tracker(
        tuple(part.start for part in parts),
        lambda state, symbol: tuple(part.step(s, symbol) for part, s in zip(parts, state)),
        accepts,
        lambda state: _tightest(f for part, s in zip(parts, state) for f in part.facts(s)),
        lambda before, symbol, after: None,
        _tightest(sentence for part in parts for sentence in part.remember),
    )


_NEGATED_PATTERN = {"NOT_CONTAINS": _contains, "NOT_ENDS_WITH": _ends_with, "NOT_STARTS_WITH": _starts_with}
_PATTERN = {"CONTAINS": _contains, "ENDS_WITH": _ends_with, "STARTS_WITH": _starts_with}


def tracker_for(spec: LogicSpec, alphabet: List[str]) -> Tracker:
    """The tracker of a condition. Raises ValueError if there is none."""
    kind, target = spec.logic_type, spec.target or ""
    if kind in ("AND", "OR", "NOT"):
        return _combined(kind, [tracker_for(child, alphabet) for child in spec.children])
    if kind in _PATTERN:
        return _PATTERN[kind](target, True)
    if kind in _NEGATED_PATTERN:
        return _NEGATED_PATTERN[kind](target, False)
    if kind == "NO_CONSECUTIVE":
        return _contains(target * 2, False)
    if kind == "EXACT_LENGTH":
        n = int(target)
        return _counter(n + 1, None, lambda s: s == n, f"More than {_count(n, None)} read.")
    if kind == "MIN_LENGTH":
        n = int(target)
        return _counter(n, None, lambda s: s == n, f"At least {_count(n, None)} read.")
    if kind == "MAX_LENGTH":
        n = int(target)
        return _counter(n + 1, None, lambda s: s <= n, f"More than {_count(n, None)} read.")
    if kind in ("MIN_COUNT", "MAX_COUNT"):
        symbol, text = target.split(":")
        n = int(text)
        if kind == "MIN_COUNT":
            return _counter(n, symbol, lambda s: s == n, f"At least {_count(n, symbol)} read.")
        return _counter(n + 1, symbol, lambda s: s <= n, f"More than {_count(n, symbol)} read.")
    if kind == "LENGTH_MOD":
        r, k = (int(part) for part in target.split(":"))
        return _modulo(k, r, None)
    if kind == "COUNT_MOD":
        symbol, r_text, k_text = target.split(":")
        return _modulo(int(k_text), int(r_text), symbol)
    if kind in ("EVEN_COUNT", "ODD_COUNT"):
        return _modulo(2, int(kind == "ODD_COUNT"), target)
    if kind in ("DIVISIBLE_BY", "NOT_DIVISIBLE_BY"):
        return _value(alphabet, int(target), kind == "DIVISIBLE_BY")
    if kind == "EVEN_NUMBER":
        return _value(alphabet, 2, True)
    if kind == "SAME_ENDS":
        return _same_ends()
    if kind == "SHORT_PALINDROME":
        return _short_palindrome(int(target))
    if kind == "BLOCKS":
        return _blocks(blocks.decode(target))
    if kind == "COUNT_COMPARE":
        return _compare(counts.decode(target))
    if kind == "SAME_AFFIXES":
        k, least = (int(part) for part in target.split(":"))
        return _same_affixes(k, least)
    if kind == "OCCURS_WITHIN":
        pattern, before, after = target.split(":")
        return _occurs_within(pattern, int(before), int(after))
    if kind == "FOLLOWED_BY":
        first, then = target.split(":")
        return _followed_by(first, then)
    if kind == "NOT_BEFORE":
        first, second = target.split(":")
        return _not_before(first, second)
    if kind in ("VALUE_MIN", "VALUE_MAX"):
        return _value_bound(alphabet, int(target), kind == "VALUE_MIN")
    if kind == "COUNT_DIFF_MOD":
        first, second, k_text = target.split(":")
        return _count_difference(first, second, int(k_text))
    if kind == "SUM_MOD":
        r, k = (int(part) for part in target.split(":"))
        return _digit_sum(alphabet, k, r)
    if kind == "VALUE_MOD":
        r, k = (int(part) for part in target.split(":"))
        return _value(alphabet, k, True, r)
    if kind in ("SYMBOL_AT", "SYMBOL_AT_END"):
        place, symbol = target.split(":")
        return (_symbol_at if kind == "SYMBOL_AT" else _symbol_from_end)(int(place), symbol)
    if kind in ("MIN_OCCURRENCES", "MAX_OCCURRENCES"):
        pattern, count = target.split(":")
        return _occurrences(pattern, int(count), kind == "MIN_OCCURRENCES")
    if kind in ("PRODUCT_EVEN", "PRODUCT_ODD"):
        return _product(kind == "PRODUCT_EVEN")
    raise ValueError(f"There is no explanation for this kind of condition: {kind}.")


# ---------------------------------------------------------------------------
# The language, as one sentence
# ---------------------------------------------------------------------------

def _condition(spec: LogicSpec) -> str:
    """The condition as words that follow "strings that"."""
    kind, target = spec.logic_type, spec.target or ""
    if kind in ("AND", "OR"):
        parts = [f"({_condition(c)})" if c.children else _condition(c) for c in spec.children]
        return f" {kind.lower()} ".join(parts)
    if kind == "NOT":
        inner = _condition(spec.children[0])
        # "are, read as binary numbers, at least 6" takes its "not" after the verb
        # only for a single condition: "not (A and B)" is not "not A, and B"
        single = inner.startswith(("are, ", "are palindromes", "are made of", "are exactly")) and not spec.children[0].children
        return f"are not{inner[3:]}" if single else f"do not ({inner})"
    words: Dict[str, str] = {
        "STARTS_WITH": "start with", "NOT_STARTS_WITH": "do not start with",
        "ENDS_WITH": "end with", "NOT_ENDS_WITH": "do not end with",
        "CONTAINS": "contain", "NOT_CONTAINS": "do not contain",
    }
    if kind in words:
        return f"{words[kind]} {show(target)}"
    if kind == "NO_CONSECUTIVE":
        return f"do not contain {show(target * 2)}"
    if kind in ("EXACT_LENGTH", "MIN_LENGTH", "MAX_LENGTH"):
        bound = {"EXACT_LENGTH": "exactly", "MIN_LENGTH": "at least", "MAX_LENGTH": "at most"}[kind]
        return f"have length {bound} {int(target)}"
    if kind in ("MIN_COUNT", "MAX_COUNT"):
        symbol, text = target.split(":")
        bound = "at least" if kind == "MIN_COUNT" else "at most"
        return f"have {bound} {_count(int(text), symbol)}"
    if kind in ("LENGTH_MOD", "COUNT_MOD"):
        parts_of = target.split(":")
        r, k = int(parts_of[-2]), int(parts_of[-1])
        if kind == "LENGTH_MOD":
            if k == 2:
                return f"have {'odd' if r else 'even'} length"
            return f"have a length that leaves remainder {r} when divided by {k}"
        if k == 2:
            return f'have an {"odd" if r else "even"} number of "{parts_of[0]}"s'
        return f'have a number of "{parts_of[0]}"s that leaves remainder {r} when divided by {k}'
    if kind in ("EVEN_COUNT", "ODD_COUNT"):
        return f'have an {"even" if kind == "EVEN_COUNT" else "odd"} number of "{target}"s'
    if kind in ("DIVISIBLE_BY", "NOT_DIVISIBLE_BY", "EVEN_NUMBER"):
        base = DeterministicValidator._radix(spec.alphabet)[0]
        named = {2: "binary", 10: "decimal"}.get(base, f"base-{base}")
        verb = "are not" if kind == "NOT_DIVISIBLE_BY" else "are"
        k = 2 if kind == "EVEN_NUMBER" else int(target)
        return f"{verb}, read as {named} numbers, divisible by {k}"
    if kind == "SAME_ENDS":
        return "start and end with the same symbol"
    if kind == "COUNT_COMPARE":
        return "have " + counts.phrase(counts.decode(target))
    if kind == "SAME_AFFIXES":
        k, least = (int(part) for part in target.split(":"))
        same = "start and end with the same symbol" if k == 1 else f"start with the same {k} symbols they end with"
        return same if least == k else f"{same} and have length at least {least}"
    if kind == "OCCURS_WITHIN":
        pattern, before, after = target.split(":")
        return (f"contain {show(pattern)} with at least {_count(int(before), None)} before it "
                f"and at most {_count(int(after), None)} after it")
    if kind == "BLOCKS":
        parts_in_order = blocks.decode(target)
        only = parts_in_order[0]
        if len(parts_in_order) == 1 and only.low == only.high == only.step == 1:
            return f"are exactly {show(only.word)}"
        return "are made of " + ", then ".join(blocks.phrase(b) for b in blocks.decode(target))
    if kind == "SHORT_PALINDROME":
        return f"are palindromes of at most {_count(int(target), None)}"
    if kind == "FOLLOWED_BY":
        first, then = target.split(":")
        return f"have every {show(first)} immediately followed by {show(then)}"
    if kind == "NOT_BEFORE":
        first, second = target.split(":")
        return f"have no {show(first)} anywhere before a {show(second)}"
    if kind in ("VALUE_MIN", "VALUE_MAX"):
        base = DeterministicValidator._radix(spec.alphabet)[0]
        named = {2: "binary", 10: "decimal"}.get(base, f"base-{base}")
        bound = "at least" if kind == "VALUE_MIN" else "at most"
        return f"are, read as {named} numbers, {bound} {int(target)}"
    if kind == "COUNT_DIFF_MOD":
        first, second, k_text = target.split(":")
        return (f'have a number of "{first}"s minus number of "{second}"s that is divisible by {int(k_text)}')
    if kind == "SUM_MOD":
        r, k = (int(part) for part in target.split(":"))
        return f"have a digit sum that leaves remainder {r} when divided by {k}"
    if kind == "VALUE_MOD":
        r, k = (int(part) for part in target.split(":"))
        base = DeterministicValidator._radix(spec.alphabet)[0]
        named = {2: "binary", 10: "decimal"}.get(base, f"base-{base}")
        return f"leave remainder {r}, read as {named} numbers and divided by {k}"
    if kind in ("SYMBOL_AT", "SYMBOL_AT_END"):
        place, symbol = target.split(":")
        where = "from the start" if kind == "SYMBOL_AT" else "from the end"
        return f'have "{symbol}" at position {int(place)} {where}'
    if kind in ("MIN_OCCURRENCES", "MAX_OCCURRENCES"):
        pattern, count = target.split(":")
        bound = "at least" if kind == "MIN_OCCURRENCES" else "at most"
        times = "time" if int(count) == 1 else "times"
        return f"contain {show(pattern)} {bound} {int(count)} {times}, overlaps counted"
    if kind in ("PRODUCT_EVEN", "PRODUCT_ODD"):
        return f"have an {'even' if kind == 'PRODUCT_EVEN' else 'odd'} product of digits"
    raise ValueError(f"There is no description for this kind of condition: {kind}.")


def describe(spec: LogicSpec) -> str:
    """The language of a spec as one sentence."""
    symbols = sorted(spec.alphabet)
    if spec.logic_type == "NOT" and (spec.children[0].logic_type, spec.children[0].target) == ("MIN_LENGTH", "0"):
        return f"The empty language over {{{', '.join(symbols)}}}: no string is accepted."
    strings = "Strings of 0s and 1s" if symbols == ["0", "1"] else f"Strings over {{{', '.join(symbols)}}}"
    return f"{strings} that {_condition(spec)}."
