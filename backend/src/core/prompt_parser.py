"""
Strict English-to-LogicSpec parser.

Every word of the request has to be accounted for. A request that is only partly
understood raises an error, because a DFA built from part of a sentence is a wrong
answer that looks right.

Order of work: hide quoted patterns, take out alphabet declarations, unify
phrasings, strip the lead-in, split on "and"/"or", then require each clause to
match one rule completely.
"""

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .limits import (
    MAX_ALPHABET, MAX_CONDITIONS, MAX_NUMBER, MAX_PATTERN_LENGTH, MAX_PROMPT_LENGTH,
    PromptError, check_spec,
)
from .models import LogicSpec


class NotUnderstood(PromptError):
    """Some part of the request matched no rule."""


_EXAMPLES = ("Try wording such as \"ends with 01\", \"does not contain 11\", "
             "\"even number of 1s\", \"length at least 3\" or \"divisible by 3\".")

NAMED_ALPHABETS = {
    "binary": "01",
    "ternary": "012",
    "three-symbol": "012",
    "decimal": "0123456789",
    "ten-digit": "0123456789",
    "hexadecimal": "0123456789abcdef",
    "hex": "0123456789abcdef",
    "sixteen-digit": "0123456789abcdef",
}
_NAMES = "|".join(sorted(NAMED_ALPHABETS, key=len, reverse=True))

_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "once": 1, "twice": 2,
}


def _fail(message: str) -> None:
    raise PromptError(message)


# ---------------------------------------------------------------------------
# Text preparation
# ---------------------------------------------------------------------------

def _sub(pattern: str, repl, text: str) -> str:
    return re.sub(pattern, repl, text, flags=re.IGNORECASE)


def _tidy(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _expand_contractions(text: str) -> str:
    text = text.translate(str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'}))
    text = _sub(r"\b(do|does|is|are|did|must|should)n'?t\b", r"\1 not", text)
    text = _sub(r"\b(?:can't|cannot)\b", "can not", text)
    text = _sub(r"\bwon't\b", "will not", text)
    # "1's" and "a's" are plurals, not opening quotes.
    return _sub(r"(?<![\w'\"])([0-9a-z])'s\b", r"\1s", text)


def _hide_quotes(text: str) -> Tuple[str, List[str]]:
    """Replace each quoted pattern by a marker so its contents are never read as words."""
    quoted: List[str] = []

    def keep(match):
        content = match.group(2)
        if not re.fullmatch(r"[0-9A-Za-z]+", content):
            _fail("A quoted pattern can only contain letters and digits.")
        if len(content) > MAX_PATTERN_LENGTH:
            _fail(f"Patterns longer than {MAX_PATTERN_LENGTH} symbols are not supported.")
        quoted.append(content)
        return f"\u00a7{len(quoted) - 1}\u00a7"

    text = re.sub(r"(['\"`])([^'\"`]*)\1", keep, text)
    if re.search(r"['\"`]", text):
        raise NotUnderstood("A quotation mark is not closed.")
    return text, quoted


def _restore(text: str, quoted: List[str]) -> str:
    return re.sub(r"\u00a7(\d+)\u00a7", lambda m: f"'{quoted[int(m.group(1))]}'", text)


def _take_alphabets(text: str, quoted: List[str]) -> Tuple[str, List[List[str]]]:
    """Remove alphabet declarations from the text and return them."""
    declared: List[List[str]] = []

    def braces(match):
        symbols = [s for s in re.split(r"[,\s]+", _restore(match.group(1), quoted).replace("'", "")) if s]
        if not symbols or any(not re.fullmatch(r"[0-9A-Za-z]", s) for s in symbols):
            _fail("An alphabet must list single letters or digits, for example {a,b,c}.")
        declared.append(list(dict.fromkeys(symbols)))
        return " "

    def named(match):
        declared.append(list(NAMED_ALPHABETS[match.group("name").lower()]))
        return " "

    text = _sub(
        r"(?:\b(?:for|in)\s+(?:all\s+)?strings?\s+)?(?:\b(?:over|on|using|with|in|for)\s+)?"
        r"(?:(?:the|an?)\s+)?(?:input\s+)?(?:(?:alphabet|sigma|\u03a3)\s*(?:is\s+|of\s+|=\s*)?)?"
        r"\{([^{}]*)\}\s*,?", braces, text)
    header = rf"(?P<name>{_NAMES})(?:\s+(?:strings|system|alphabet|digits?|numbers?))?"
    text = _sub(rf"\b(?:in|for|over|on|using)\s+(?:(?:the|an?)\s+)?(?:in\s+)?{header}\s*,", named, text)
    text = _sub(rf"\b(?:over|on|using)\s+(?:(?:the|an?)\s+)?(?P<name>{_NAMES})\s+alphabet\b", named, text)
    text = _sub(rf"\s+in\s+(?P<name>{_NAMES})$", named, text)
    return _tidy(text), declared


_NUM = r"(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten)"


def _unify_phrasing(text: str) -> str:
    """Rewrite equivalent wordings to one form. Meaning must not change here."""
    text = _sub(r">=|\u2265", " at least ", text)
    text = _sub(r"<=|\u2264", " at most ", text)
    text = _sub(r"==|=", " is ", text)
    text = _sub(r">", " more than ", text)
    text = _sub(r"<", " fewer than ", text)
    text = _sub(r"%", " mod ", text)
    text = _tidy(text)
    text = _sub(r"\bmodulo\b", "mod", text)
    text = _sub(r"\bequals\b|\bequal to\b(?= \d)", "is", text)
    text = _sub(r"\bis is\b", "is", text)
    text = _sub(r"\bgreater than or is\b|\bgreater than or equal to\b", "at least", text)
    text = _sub(r"\b(?:less|fewer) than or is\b|\b(?:less|fewer) than or equal to\b", "at most", text)
    text = _sub(r"\b(?:no|not) more than\b", "at most", text)
    text = _sub(r"\b(?:no|not) (?:less|fewer) than\b", "at least", text)
    text = _sub(r"\bgreater than\b|\blonger than\b", "more than", text)
    text = _sub(r"\bshorter than\b|\bless than\b", "fewer than", text)
    text = _sub(r"\blonger\b(?= than)", "more", text)
    unit = r"(?= (?:characters?|symbols?|letters?|digits?|bits?|occurrences?|ones?\b|zeroe?s?\b|\u00a7|[0-9a-z]'?s?\b))"
    text = _sub(rf"(?<!least )(?<!most )\b({_NUM}) or more\b{unit}", r"at least \1", text)
    text = _sub(rf"(?<!least )(?<!most )\b({_NUM}) or (?:fewer|less)\b{unit}", r"at most \1", text)
    # Ranges contain "and", so they are folded into one token before splitting.
    text = _sub(rf"\b(?:between|from) ({_NUM}) (?:and|to) ({_NUM})\b", r"<\1:\2>", text)
    text = _sub(r"\b(?:in )?(?:the )?range \[ ?(\d+) ?, ?(\d+) ?\]", r"<\1:\2>", text)
    text = _sub(r"\bbut not\b", "and not", text)
    text = _sub(r",? \bbut\b ", " and ", text)
    text = _sub(r", ?(and|or)\b", r" \1", text)
    return _tidy(text)


_LEAD_IN = (
    r"^(?:please )?"
    r"(?:(?:design|construct|build|create|make|generate|draw|write|give me|show me|i want|i need)\b ?)?"
    r"(?:(?:a |an |the )?(?:minimal |deterministic |complete )?"
    r"(?:dfa|deterministic finite automaton|finite automaton|finite state machine|automaton|state machine|machine)\b,? ?)?"
    r"(?:(?:that|which|to|for)\b ?)?"
    r"(?:(?:accepts?|accepting|recogni[sz]es?|recogni[sz]ing|matches|matching)\b ?)?"
    r"(?:only )?"
    r"(?:(?:the )?(?:language|set) (?:of )?)?"
    r"(?:consisting of )?"
)

_SUBJECT = (
    r"^(?:(?:all|the|every|any|those|a|an) )*"
    r"(?:(?P<base>binary|ternary|decimal|hexadecimal|hex) )?"
    r"(?:(?P<noun>strings?|words?|inputs?|sequences?|numbers?(?! of)|integers?)(?![\w-]) ?)?"
    r"(?:(?:that|which|where|whose|such that|in which) )?"
    r"(?:(?:the )?(?:strings?|inputs?|words?|it|they) )?"
    r"(?:(?:the|its) )?"
)


# ---------------------------------------------------------------------------
# Clauses
# ---------------------------------------------------------------------------

@dataclass
class Atom:
    kind: str                      # STARTS, ENDS, CONTAINS, ... or a BARE_* placeholder
    negated: bool = False
    pattern: Optional[str] = None  # pattern or counted symbol
    low: Optional[int] = None
    high: Optional[int] = None
    base: Optional[str] = None     # alphabet implied by "binary numbers ..."


_SYM = r"(?P<sym>\u00a7\d+\u00a7|zeroe?(?=s)|zero|one|[0-9A-Za-z])(?:'?s)?"
# Unquoted patterns are limited to digits and short a/b/c runs, so that ordinary
# words ("vowel", "even") are never taken for a pattern.
_PAT = r"(?P<pat>\u00a7\d+\u00a7|zero|one|[0-9]+|[abc]+|[A-Za-z])"
_ART = r"(?:(?:a|an|the) )?"
_NOUN = r"(?:(?:substring|sub-string|subsequence of consecutive symbols|pattern|string|symbol|letter|character|digit|bit) )?"
_CMP = r"(?P<cmp>exactly|at least|at most|more than|fewer than)"
_N = rf"(?P<n>{_NUM})"
_HAVE = r"(?:(?:contains?|containing|has|have|having|with|of) )?"
_UNIT = r"(?:characters?|symbols?|letters?|digits?|bits?|chars?)"
_RANGE = r"<(?P<lo>\w+):(?P<hi>\w+)>"
_MULTIPLE = r"(?:evenly )?(?:divisible by|(?:a )?multiples? of)"
_CONTAINS_VERB = r"(?:contains?|containing|includes?|including|has|have|having|with)"
_START_VERB = (
    r"(?:(?:starts?|starting|begins?|beginning|initiates?|initiating)(?: (?:with|in))?"
    r"|(?:(?:has|have|having|with) (?:the |a )?)?prefix(?:ed (?:by|with))?"
    r"|left-anchored by|first (?:symbol|letter|character|digit|bit) is)"
)
_END_VERB = (
    r"(?:(?:ends?|ending|terminates?|terminating)(?: (?:with|in))?"
    r"|(?:(?:has|have|having|with) (?:the |a )?)?suffix(?:ed (?:by|with))?"
    r"|right-anchored by|last (?:symbol|letter|character|digit|bit) is)"
)


class _Clause:
    def __init__(self, quoted: List[str]):
        self.quoted = quoted

    # -- helpers ----------------------------------------------------------
    def text_of(self, token: str) -> str:
        marker = re.fullmatch(r"\u00a7(\d+)\u00a7", token)
        if marker:
            return self.quoted[int(marker.group(1))]
        word = token.lower()
        if word in ("zero", "zeroe", "one"):
            return "1" if word == "one" else "0"
        return token

    def symbol(self, token: str) -> str:
        value = self.text_of(token)
        if len(value) != 1:
            _fail(f"Counting '{value}' is not supported; only single symbols can be counted.")
        return value

    @staticmethod
    def number(token: str) -> int:
        value = _NUMBER_WORDS.get(token.lower())
        if value is None:
            if not token.isdigit():
                raise NotUnderstood(f"'{token[:20]}' is not a number.")
            value = int(token)
        if value > MAX_NUMBER:
            _fail(f"Numbers above {MAX_NUMBER} are not supported.")
        return value

    def bounds(self, cmp: Optional[str], value: int) -> Tuple[Optional[int], Optional[int]]:
        cmp = (cmp or "exactly").lower()
        if cmp == "at least":
            return value, None
        if cmp == "at most":
            return None, value
        if cmp == "more than":
            return value + 1, None
        if cmp == "fewer than":
            if value == 0:
                _fail("Nothing can be fewer than zero.")
            return None, value - 1
        return value, value

    def span(self, match) -> Tuple[int, int]:
        low, high = self.number(match["lo"]), self.number(match["hi"])
        if low > high:
            _fail(f"The range {low} to {high} is empty.")
        return low, high

    def mod(self, kind: str, divisor: str, remainder: str, symbol: Optional[str] = None) -> Atom:
        k, r = self.number(divisor), self.number(remainder)
        if k == 0:
            _fail("A remainder modulo 0 is not defined.")
        if r >= k:
            _fail(f"A remainder after dividing by {k} must be smaller than {k}.")
        return Atom(kind, pattern=symbol, low=r, high=k)

    def affix(self, kind: str, match) -> Atom:
        return Atom(kind, pattern=self.text_of(match["pat"]))

    # -- rules ------------------------------------------------------------
    def rules(self):
        """(regex, builder) pairs. A clause must match one regex completely."""
        parity = r"(?P<p>even|odd)"
        length = r"(?:(?:a|the) )?(?:length|len)"
        number_of = r"(?:(?:a|an|the) )?(?:number|count|amount|quantity) of"
        count_of = rf"(?:{number_of} |# of )?{_SYM}(?: count)?"

        def length_atom(m, low=None, high=None):
            if low is None and high is None:
                low, high = self.bounds(m.groupdict().get("cmp"), self.number(m["n"]))
            return Atom("LENGTH", low=low, high=high)

        def count_atom(m, low=None, high=None):
            if low is None and high is None:
                low, high = self.bounds(m.groupdict().get("cmp"), self.number(m["n"]))
            return Atom("COUNT", pattern=self.symbol(m["sym"]), low=low, high=high)

        def times(m):
            word = m.groupdict().get("w")
            value = self.number(word or m["n"])
            return count_atom(m, *self.bounds(m["cmp"], value))

        def divisible(m):
            k = self.number(m["n"])
            if k == 0:
                _fail("Divisibility by 0 is not defined.")
            return Atom("DIVISIBLE", low=k, base=m.groupdict().get("nbase"))

        def consecutive(m):
            pattern = self.text_of(m["pat"] if m["pat"] else m["sym"])
            times_in_a_row = self.number(m["run"] or "two")
            if len(pattern) > 1 and len(set(pattern)) == 1:
                _fail(f"'consecutive {pattern}' is ambiguous. Say \"does not contain {pattern}\" or name one symbol.")
            if times_in_a_row < 2 or times_in_a_row * len(pattern) > MAX_PATTERN_LENGTH:
                _fail("This run of consecutive symbols is not supported.")
            return Atom("CONSECUTIVE", pattern=pattern * times_in_a_row)

        def bare_bound(m):
            low, high = self.bounds(m["cmp"], self.number(m["n"]))
            return Atom("BARE_BOUND", low=low, high=high)

        return [
            # length
            (rf"{_HAVE}{length}(?: of)?(?: is)?(?: {_CMP})? {_N}(?: {_UNIT})?", length_atom),
            (rf"{_HAVE}(?:(?:a|the) )?(?:minimum|min) length(?: of| is)? {_N}(?: {_UNIT})?",
             lambda m: length_atom(m, low=self.number(m["n"]))),
            (rf"{_HAVE}(?:(?:a|the) )?(?:maximum|max) length(?: of| is)? {_N}(?: {_UNIT})?",
             lambda m: length_atom(m, high=self.number(m["n"]))),
            (rf"{_HAVE}{_CMP} length {_N}", length_atom),
            (rf"(?:is )?{_HAVE}{_CMP} {_N} {_UNIT}(?: long| in length)?", length_atom),
            (rf"(?:is )?{_HAVE}{_N} {_UNIT} (?:long|in length)", length_atom),
            (rf"{_HAVE}{length}(?: of)?(?: is)? {_RANGE}(?: {_UNIT})?",
             lambda m: length_atom(m, *self.span(m))),
            (rf"(?:is )?{_HAVE}{_RANGE} {_UNIT}(?: long| in length)?",
             lambda m: length_atom(m, *self.span(m))),
            (rf"{_HAVE}(?:an? )?{parity} length",
             lambda m: Atom("LENGTH_MOD", low=int(m["p"].lower() == "odd"), high=2)),
            (rf"{_HAVE}{length}(?: is)? {parity}",
             lambda m: Atom("LENGTH_MOD", low=int(m["p"].lower() == "odd"), high=2)),
            (rf"{_HAVE}(?:an? )?{parity} number of {_UNIT}",
             lambda m: Atom("LENGTH_MOD", low=int(m["p"].lower() == "odd"), high=2)),
            (rf"{_HAVE}{length}(?: is)? {_MULTIPLE} {_N}",
             lambda m: self.mod("LENGTH_MOD", m["n"], "0")),
            (rf"{_HAVE}{length} mod (?P<k>\d+)(?: is)? (?P<r>\d+)",
             lambda m: self.mod("LENGTH_MOD", m["k"], m["r"])),
            # counting one symbol
            (rf"{_HAVE}(?:an? )?{parity} (?:number|count|amount|quantity) of {_SYM}",
             lambda m: Atom("PARITY", pattern=self.symbol(m["sym"]), low=int(m["p"].lower() == "odd"))),
            (rf"{_HAVE}{number_of} {_SYM}(?: is)? {parity}",
             lambda m: Atom("PARITY", pattern=self.symbol(m["sym"]), low=int(m["p"].lower() == "odd"))),
            (rf"{_HAVE}{number_of} {_SYM}(?: is)? {_MULTIPLE} {_N}",
             lambda m: self.mod("COUNT_MOD", m["n"], "0", self.symbol(m["sym"]))),
            (rf"{_HAVE}{count_of} mod (?P<k>\d+)(?: is)? (?P<r>\d+)",
             lambda m: self.mod("COUNT_MOD", m["k"], m["r"], self.symbol(m["sym"]))),
            (rf"{_HAVE}{number_of} {_SYM}(?: is)?(?: {_CMP})? {_N}", count_atom),
            (rf"{_HAVE}{number_of} {_SYM}(?: is)? {_RANGE}",
             lambda m: count_atom(m, *self.span(m))),
            (rf"{_HAVE}{_CMP} {_N} (?:(?:occurrences?|copies) of )?{_ART}{_NOUN}{_SYM}", count_atom),
            (rf"{_HAVE}{_N} (?:occurrences?|copies) of {_ART}{_NOUN}{_SYM}",
             lambda m: (_fail("Say \"exactly\", \"at least\" or \"at most\" before the number."))),
            (rf"{_HAVE}{_RANGE} (?:(?:occurrences?|copies) of )?{_ART}{_NOUN}{_SYM}",
             lambda m: count_atom(m, *self.span(m))),
            (rf"{_CONTAINS_VERB} {_ART}{_NOUN}{_SYM} {_CMP} (?:{_N} times|(?P<w>once|twice))", times),
            # divisibility of the value
            (rf"(?:(?:is|are) )?(?:(?:represents?|representing|encodes?|encoding) )?"
             rf"(?:(?:a|an|the) )?(?:(?P<nbase>binary|ternary|decimal|hexadecimal|hex) )?"
             rf"(?:(?:numbers?|integers?|values?) )?(?:(?:that|which) )?(?:(?:is|are) )?{_MULTIPLE} {_N}",
             divisible),
            # product of the digits
            (rf"(?:(?:have|has|having|with) )?(?:(?:a|an|the) )?product(?: of (?:(?:the|all|its) )?(?:digits|symbols))?"
             rf"(?: is)? {parity}",
             lambda m: Atom("PRODUCT", low=int(m["p"].lower() == "odd"))),
            (rf"(?:(?:have|has|having|with) )?(?:(?:a|an) )?{parity} product(?: of (?:(?:the|all|its) )?(?:digits|symbols))?",
             lambda m: Atom("PRODUCT", low=int(m["p"].lower() == "odd"))),
            # runs
            (rf"(?:{_CONTAINS_VERB} )?(?:any )?(?:(?P<run>two|three|2|3) )?(?:consecutive|adjacent) (?:{_PAT}|{_SYM})",
             consecutive),
            # prefix, suffix, substring
            (rf"{_START_VERB} {_ART}{_NOUN}{_PAT}", lambda m: self.affix("STARTS", m)),
            (rf"{_END_VERB} {_ART}{_NOUN}{_PAT}", lambda m: self.affix("ENDS", m)),
            (rf"{_CONTAINS_VERB} (?:any )?{_ART}{_NOUN}{_PAT}", lambda m: self.affix("CONTAINS", m)),
            (rf"{_CONTAINS_VERB} (?:any )?{_SYM}",
             lambda m: Atom("CONTAINS", pattern=self.symbol(m["sym"]))),
            (rf"(?:substring) {_PAT}", lambda m: self.affix("CONTAINS", m)),
            # fragments that borrow their other half from a neighbouring clause
            (r"(?:starts?|starting|begins?|beginning)", lambda m: Atom("BARE_START")),
            (r"(?:ends?|ending)", lambda m: Atom("BARE_END")),
            (rf"{_CMP} {_N}", bare_bound),
            (rf"{_ART}{_NOUN}{_PAT}", lambda m: self.affix("BARE_OBJECT", m)),
        ]

    # -- one clause -------------------------------------------------------
    def parse(self, clause: str) -> Atom:
        original = clause

        if re.fullmatch(r"(?:(?:the|only) )*empty (?:string|word)(?: only)?", clause, re.I):
            return Atom("LENGTH", low=0, high=0)
        if re.fullmatch(r"non-?empty(?: (?:binary )?(?:strings?|words?))?", clause, re.I):
            return Atom("LENGTH", low=1)
        numbers = re.fullmatch(r"(?:(?:all|the) )?(odd|even) (?:(binary|decimal) )?numbers?", clause, re.I)
        if numbers:
            return self._parity_of_value(numbers[1], numbers[2])

        subject = re.match(_SUBJECT, clause, re.I)
        base, noun = subject["base"], (subject["noun"] or "").lower()
        text = clause[subject.end():]

        negated = False
        prefix = re.match(r"(?:(?:do|does|did|is|are|must|should|can|may|will) not(?: be)? |not |never )", text, re.I)
        if prefix:
            negated, text = True, text[prefix.end():]
        no_after_verb = re.match(r"(has|have|having|with|contains?|containing|includes?|including) no ", text, re.I)
        without = re.match(r"(?:no|without|excluding|avoids?|avoiding|free of|free from|lacks?|lacking) ", text, re.I)
        if no_after_verb or without:
            if negated:
                _fail("A double negative is ambiguous. Please state the condition positively.")
            negated = True
            if no_after_verb:
                text = f"{no_after_verb[1]} {text[no_after_verb.end():]}"
            else:
                rest = text[without.end():]
                text = rest if re.match(r"(?:prefix|suffix)\b", rest, re.I) else f"contains {rest}"
        inner = re.search(r"\b(is|are) (?:not|never)\b", text, re.I)
        if inner:
            if negated:
                _fail("A double negative is ambiguous. Please state the condition positively.")
            negated, text = True, text[:inner.start()] + inner[1] + text[inner.end():]

        if re.fullmatch(r"(?:(?:is|are) )?(?:(?:a|an) )?palindromes?", text, re.I):
            _fail("Palindromes are not a regular language, so no DFA exists for them.")

        if noun.startswith("number"):
            value_parity = re.fullmatch(r"(?:is |are )?(odd|even)", text, re.I)
            if value_parity:
                atom = self._parity_of_value(value_parity[1], base)
                atom.negated ^= negated
                return atom

        for pattern, build in self.rules():
            match = re.fullmatch(pattern, text, re.I)
            if match:
                atom = build(match)
                # A borrowed object must be bare: "only a" is not the same as "a".
                if atom.kind == "BARE_OBJECT" and subject[0].strip().lower() not in ("", "a", "an", "the"):
                    break
                atom.negated = negated
                atom.base = atom.base or base
                return atom

        shown = _restore(original, self.quoted)
        shown = shown if len(shown) <= 60 else shown[:57] + "..."
        raise NotUnderstood(f"I could not understand \"{shown}\". {_EXAMPLES}")

    @staticmethod
    def _parity_of_value(parity: str, base: Optional[str]) -> Atom:
        if (base or "binary").lower() not in ("binary", "decimal"):
            _fail("Odd and even numbers are only supported in binary or decimal.")
        return Atom("DIVISIBLE", negated=parity.lower() == "odd", low=2, base=base)


# ---------------------------------------------------------------------------
# Whole request
# ---------------------------------------------------------------------------

def _check_not_regular(body: str) -> None:
    """Give a clear reason for common requests that no DFA can satisfy."""
    subject = re.match(_SUBJECT, body, re.I)
    text = body[subject.end():]
    same = re.fullmatch(
        r"(?:(?:contains?|containing|has|have|having|with) )?(?:(?:an?|the) )?(?:equal|same) (?:number|count|amount) of "
        r"(\S+?)'?s? and (\S+?)'?s?", text, re.I)
    compared = re.fullmatch(
        r"(?:(?:contains?|containing|has|have|having|with) )?(?:as many (\S+?)'?s? as (\S+?)'?s?"
        r"|more (\S+?)'?s? than (\S+?)'?s?"
        r"|(?:the )?number of (\S+?)'?s? (?:is (?:equal to |the same as )?|equals |equal to )(?:the )?(?:number of )?(\S+?)'?s?)",
        text, re.I)
    pair = [g for g in (same or compared).groups() if g] if (same or compared) else []
    if len(pair) == 2 and pair[0] != pair[1] and all(len(p) == 1 or p.startswith("\u00a7") for p in pair):
        _fail("Comparing how often two symbols occur is not a regular language, so no DFA exists for it.")


def _clauses(body: str, quoted: List[str]) -> Tuple[str, List[Atom]]:
    body = _sub(r"^(?:either|both) ", "", body)
    parts = re.split(r" (and|or) ", body, flags=re.IGNORECASE)
    operators = {p.lower() for p in parts[1::2]}
    if len(operators) > 1:
        _fail("Mixing \"and\" with \"or\" is ambiguous. Please use only one of them.")
    operator = operators.pop().upper() if operators else "AND"
    texts = parts[0::2]
    if len(texts) > MAX_CONDITIONS:
        _fail(f"At most {MAX_CONDITIONS} conditions can be combined.")

    parser = _Clause(quoted)
    texts = [re.sub(r"^(?:either|both|also) ", "", t, flags=re.I) for t in texts]
    atoms = [parser.parse(t) for t in texts]

    ambiguous = "It is not clear how far the \"not\" reaches. Please repeat it for each condition."
    negated_before = False
    for i, atom in enumerate(atoms):
        bare_verb = re.match(r"(?:start|begin|end|contain|have|include|terminate)\b", texts[i], re.I)
        if negated_before and not atom.negated and (bare_verb or atom.kind.startswith("BARE")):
            _fail(ambiguous)
        negated_before = negated_before or atom.negated

    for i, atom in enumerate(atoms):
        if atom.kind in ("BARE_START", "BARE_END"):
            # "start and end with 1"
            partner = atoms[i + 1] if i + 1 < len(atoms) else None
            wanted = "ENDS" if atom.kind == "BARE_START" else "STARTS"
            if not partner or partner.kind != wanted or partner.negated or atom.negated:
                raise NotUnderstood(f"A condition is incomplete. {_EXAMPLES}")
            atoms[i] = Atom("STARTS" if atom.kind == "BARE_START" else "ENDS", pattern=partner.pattern)
        elif atom.kind == "BARE_BOUND":
            # "length at least 2 and at most 4": the second bound completes a range
            previous = atoms[i - 1] if i else None
            completes = previous is not None and previous.kind in ("LENGTH", "COUNT") and (
                (previous.high is None and atom.low is None) or (previous.low is None and atom.high is None))
            if not completes:
                raise NotUnderstood(f"A condition is incomplete. {_EXAMPLES}")
            if previous.negated or atom.negated:
                _fail(ambiguous)
            atoms[i] = Atom(previous.kind, pattern=previous.pattern, low=atom.low, high=atom.high)
        elif atom.kind == "BARE_OBJECT":
            # "contains 'ab' or 'ba'"
            previous = atoms[i - 1] if i else None
            if not previous or previous.kind not in ("STARTS", "ENDS", "CONTAINS"):
                raise NotUnderstood(f"A condition is incomplete. {_EXAMPLES}")
            if previous.negated or atom.negated:
                _fail(ambiguous)
            if operator == "AND" and previous.kind != "CONTAINS":
                _fail("Listing two beginnings or endings with \"and\" is ambiguous. Did you mean \"or\"?")
            atoms[i] = Atom(previous.kind, pattern=atom.pattern)
    return operator, atoms


def _alphabet(atoms: List[Atom], declared: List[List[str]]) -> List[str]:
    for atom in atoms:
        if atom.base:
            declared.append(list(NAMED_ALPHABETS[atom.base.lower()]))
    used = list(dict.fromkeys(c for a in atoms if a.pattern for c in a.pattern))

    if declared:
        if any(set(d) != set(declared[0]) for d in declared):
            _fail("The request names two different alphabets.")
        alphabet = declared[0]
        missing = [c for c in used if c not in alphabet]
        if missing:
            _fail(f"'{missing[0]}' is not in the alphabet {{{', '.join(alphabet)}}}.")
    elif set(used) <= {"0", "1"}:
        alphabet = ["0", "1"]
    elif len(used) == 1:
        symbol = used[0]
        if symbol.isalpha():
            alphabet = [symbol, "a" if symbol == "b" else "b"]
        else:
            alphabet = ["0", "1", symbol]
    else:
        alphabet = set(used)
        if alphabet & {"0", "1"}:
            alphabet |= {"0", "1"}
        letters = [c for c in alphabet if c.isalpha()]
        if len(letters) == 1:
            alphabet.add("a" if letters[0] == "b" else "b")
        alphabet = sorted(alphabet)

    if len(alphabet) > MAX_ALPHABET:
        _fail(f"Alphabets with more than {MAX_ALPHABET} symbols are not supported.")

    kinds = {a.kind for a in atoms}
    # A base is never inferred from the symbols in a pattern: it has to be named.
    bases = [set(digits) for digits in NAMED_ALPHABETS.values()] if declared else [{"0", "1"}]
    if "DIVISIBLE" in kinds and set(alphabet) not in bases:
        _fail("Divisibility needs a number base. Use binary, ternary, decimal or hexadecimal digits.")
    if "PRODUCT" in kinds and not all(c.isdigit() for c in alphabet):
        _fail("The product of the symbols is only defined for digit alphabets.")
    return alphabet


def _spec(atom: Atom, alphabet: List[str]) -> LogicSpec:
    def node(logic_type, target=None, children=None):
        return LogicSpec(logic_type=logic_type, target=target, alphabet=list(alphabet), children=children or [])

    def negate(inner):
        return node("NOT", children=[inner]) if atom.negated else inner

    def flipped(positive, negative, target=None):
        return node(negative if atom.negated else positive, target)

    kind, pattern, low, high = atom.kind, atom.pattern, atom.low, atom.high
    if kind == "STARTS":
        return flipped("STARTS_WITH", "NOT_STARTS_WITH", pattern)
    if kind == "ENDS":
        return flipped("ENDS_WITH", "NOT_ENDS_WITH", pattern)
    if kind == "CONTAINS":
        return flipped("CONTAINS", "NOT_CONTAINS", pattern)
    if kind == "CONSECUTIVE":
        if not atom.negated:
            return node("CONTAINS", pattern)
        # NO_CONSECUTIVE t means "tt never occurs".
        half = pattern[: len(pattern) // 2]
        return node("NO_CONSECUTIVE", half) if half * 2 == pattern else node("NOT_CONTAINS", pattern)
    if kind == "DIVISIBLE":
        return flipped("DIVISIBLE_BY", "NOT_DIVISIBLE_BY", str(low))
    if kind == "PRODUCT":
        odd = bool(low) != atom.negated
        return node("PRODUCT_ODD" if odd else "PRODUCT_EVEN")
    if kind == "PARITY":
        odd = bool(low) != atom.negated
        return node("ODD_COUNT" if odd else "EVEN_COUNT", pattern)
    if kind == "LENGTH_MOD":
        if atom.negated and high == 2:
            return node("LENGTH_MOD", f"{1 - low}:2")
        return negate(node("LENGTH_MOD", f"{low}:{high}"))
    if kind == "COUNT_MOD":
        return negate(node("COUNT_MOD", f"{pattern}:{low}:{high}"))

    # LENGTH and COUNT: a lower bound, an upper bound, or both
    unit = "LENGTH" if kind == "LENGTH" else "COUNT"
    prefix = "" if kind == "LENGTH" else f"{pattern}:"
    if kind == "LENGTH" and low == high:
        return negate(node("EXACT_LENGTH", str(low)))
    bounds = []
    if low is not None:
        bounds.append(node(f"MIN_{unit}", f"{prefix}{low}"))
    if high is not None:
        bounds.append(node(f"MAX_{unit}", f"{prefix}{high}"))
    return negate(bounds[0] if len(bounds) == 1 else node("AND", children=bounds))


def parse_prompt(prompt: str) -> LogicSpec:
    """
    Turn a request into a LogicSpec.

    Raises PromptError (a ValueError) when the request cannot be answered, and its
    subclass NotUnderstood when some of the wording matched no rule.
    """
    if not prompt or not prompt.strip():
        raise NotUnderstood("The request is empty.")
    if len(prompt) > MAX_PROMPT_LENGTH:
        _fail(f"The request is longer than {MAX_PROMPT_LENGTH} characters.")
    if "\u00a7" in prompt:
        raise NotUnderstood("The request contains an unsupported character.")

    text = _tidy(_expand_contractions(prompt))
    text = re.sub(r"[\s.!?]+$", "", text)
    text, quoted = _hide_quotes(text)
    text, declared = _take_alphabets(text, quoted)
    body = _unify_phrasing(text)
    body = body[re.match(_LEAD_IN, body, re.I).end():].strip(" ,:")
    if not body:
        raise NotUnderstood(f"The request does not state a condition. {_EXAMPLES}")

    _check_not_regular(body)
    if re.search(r",", body):
        raise NotUnderstood(f"Please join conditions with \"and\" or \"or\" instead of commas. {_EXAMPLES}")

    operator, atoms = _clauses(body, quoted)
    alphabet = _alphabet(atoms, declared)
    children = [_spec(atom, alphabet) for atom in atoms]
    spec = children[0] if len(children) == 1 else LogicSpec(
        logic_type=operator, alphabet=list(alphabet), children=children)
    check_spec(spec)
    return spec
