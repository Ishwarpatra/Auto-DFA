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

from . import blocks, counts, textbook
from .limits import (
    MAX_ALPHABET, MAX_CONDITIONS, MAX_NUMBER, MAX_PATTERN_LENGTH, MAX_PRODUCT_CELLS, MAX_PROMPT_LENGTH,
    PromptError, check_spec,
)
from .models import LogicSpec
from .validator import DeterministicValidator


class NotUnderstood(PromptError):
    """Some part of the request matched no rule."""


_EXAMPLES = ("Try wording such as \"ends with 01\", \"does not contain 11\", "
             "\"even number of 1s\", \"length at least 3\" or \"divisible by 3\".")

NAMED_ALPHABETS = {
    "binary": "01",
    "ternary": "012",
    "three-symbol": "012",
    "octal": "01234567",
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
    text = _sub(r"\b(do|does|did|is|are|was|were|has|have|had|must|should|would|could|need)n'?t\b", r"\1 not", text)
    text = _sub(r"\b(?:can't|cannot)\b", "can not", text)
    text = _sub(r"\bwon't\b", "will not", text)
    # Possessives are not opening quotes: "the string's length", "zero's".
    text = _sub(r"\b(?:(?:the|a|an|each) )?(?:string|word|input)'s\b", "the", text)
    text = _sub(r"\b(zero|one|letter|symbol|digit|bit)'s\b", r"\1s", text)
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


# "over a,b" and "over a and b", without the braces
_ONE = r"[0-9a-z](?!\w)"
_AFTER_LIST = (r"that|which|who|where|whose|such|in|with|without|having|starting|ending|containing|beginning"
               r"|starts?|ends?|contains?|has|have|is|are|of|do|does|not")
_PLAIN_LIST = (rf"(?<!length )(?<!value )\bover (?:the )?(?:(?:input )?alphabet (?:of )?|(?:symbols|letters|digits) )?"
               rf"(?P<list>{_ONE}(?:\s*(?:,\s*(?:and )?|\band )\s*{_ONE})+)\s*,?"
               rf"(?=\s*(?:$|[;:.)]|(?:(?:and|or|but) )?(?:{_AFTER_LIST})\b|(?:strings?|words?)\b))")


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

    def plain_list(match):
        symbols = re.split(r"(?:\s|,|\band\b)+", match["list"])
        declared.append(list(dict.fromkeys(symbols)))
        return " "

    def unary(match):
        declared.append([match["x"]])
        return match["lead"]

    def of_symbols(match):
        if re.search(r"\b(?:start|end|begin|contain|includ|with|has|have)", match["lead"], re.I):
            return match.group(0)
        symbols = [match["x"], match["y"]] if match["x"] else ["0", "1"]
        declared.append(list(dict.fromkeys(symbols)))
        return match["lead"] + match["noun"]

    text = _sub(r"^(?P<lead>(?:[a-z]+ )*?(?:strings?|words?) )of (?:the (?:symbol|letter) )?(?P<x>[0-9a-z])(?:'?s)? "
                r"(?=whose length\b)", unary, text)
    text = _sub(
        r"^(?P<lead>(?:[a-z]+ )*?)(?P<noun>strings?|words?) (?:of|consisting of|made (?:up )?of|composed of) "
        r"(?:the (?:symbols|letters|digits) )?(?:(?P<x>[0-9a-z])'?s and (?P<y>[0-9a-z])'?s|0 and 1),?"
        r"(?=$| (?:that|which|with|where|in which|starting|ending|containing|having|beginning|of)\b)",
        of_symbols, text)
    text = _sub(
        r"(?:\b(?:for|in)\s+(?:all\s+)?strings?\s+)?(?:\b(?:over|on|using|with|in|for)\s+)?"
        r"(?:(?:the|an?)\s+)?(?:input\s+)?(?:(?:alphabet|sigma|\u03a3)\s*(?:is\s+|of\s+|=\s*)?)?"
        r"\{([^{}]*)\}\s*,?", braces, text)
    text = _sub(_PLAIN_LIST, plain_list, text)
    header = rf"(?P<name>{_NAMES})(?:\s+(?:strings|system|alphabet|digits?|numbers?))?"
    text = _sub(rf"\b(?:in|for|over|on|using)\s+(?:(?:the|an?)\s+)?(?:in\s+)?{header}\s*,", named, text)
    text = _sub(rf"\b(?:over|on|using)\s+(?:(?:the|an?)\s+)?(?P<name>{_NAMES})\s+alphabet\b", named, text)
    text = _sub(rf"\s+in\s+(?P<name>{_NAMES})$", named, text)
    return _tidy(text), declared


_NUM = r"(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten)"


_COMPARISONS = {
    ">=": "at least", "=>": "at least", "\u2265": "at least",
    "<=": "at most", "=<": "at most", "\u2264": "at most",
    "=": "is", "==": "is", "!=": "is not", "\u2260": "is not",
    ">": "more than", "<": "fewer than",
}


def _comparison(match) -> str:
    symbols = re.sub(r"\s", "", match.group(0))
    if symbols not in _COMPARISONS:
        _fail(f"The comparison '{symbols[:10]}' is not supported. Use =, <, >, <= or >=.")
    return f" {_COMPARISONS[symbols]} "


_VERB_BEFORE = r"\b(?:with|without|excluding|contains?|containing|includes?|including|has|have|having) $"
# "3 or more characters" is about the length, and "consecutive" has its own rule.
_NOT_A_SYMBOL_COUNT = (r" consecutive\b"
                       r"| (?:characters?|symbols?|letters?|digits?|bits?)(?=$| and\b| or\b| long\b| in length\b)")


def _count_range(comparison: str):
    """"two or more 1s" after "with" counts them; on its own it can mean 111..."""
    def rewrite(match):
        if not (re.search(_VERB_BEFORE, match.string[:match.start()], re.I)
                or re.match(_NOT_A_SYMBOL_COUNT, match.string[match.end():], re.I)):
            _fail(f"\"{match[0][:20]}\" needs \"with\" or \"containing\" before it: on its own it can mean strings "
                  f"made only of that symbol, which is not supported.")
        return f"{comparison} {match[1]}"
    return rewrite


_AS_VERB = {"suffix": {"contain": "end", "contains": "ends", "containing": "ending"},
            "prefix": {"contain": "start", "contains": "starts", "containing": "starting"}}


def _unify_phrasing(text: str) -> str:
    """Rewrite equivalent wordings to one form. Meaning must not change here."""
    text = re.sub(r"[<>=!\u2260\u2264\u2265](?:\s*[<>=!\u2260\u2264\u2265])*", _comparison, text)
    text = _sub(r"%", " mod ", text)
    text = _tidy(text)
    # "longer than 3" is about the length, so the word "length" is kept.
    for words, meaning in (("(?:no|not) longer", "at most"), ("(?:no|not) shorter", "at least"),
                           ("longer", "more than"), ("shorter", "fewer than")):
        text = _sub(rf"\b(?:length(?: is)? )?(?:(?:is|are) )?{words} than(?= {_NUM}\b)",
                    f"length {meaning}", text)
    for words, meaning in (("more|greater|longer", "at least"), ("less|fewer|shorter", "at most")):
        text = _sub(rf"\b(length(?: of| is)?) ({_NUM}) or (?:{words})(?=$| and\b)", rf"\1 {meaning} \2", text)
    text = _sub(r"\b(even|odd)[- ]length(?:ed)? (strings?|words?)\b", r"\2 of \1 length", text)
    text = _sub(r"\blength of (?:the|each|a|an) (?:input )?(?:string|word|input)\b", "length", text)
    text = _sub(r"\b((?:number|count) of \S+) (?:in|of) (?:the|each|a|an) (?:input )?(?:string|word|input)\b"
                r"(?= (?:is|mod)\b| and\b| or\b|$)", r"\1", text)
    text = _sub(r"\b(contains?|containing|includes?|including|has|have|having|with) both "
                r"(?=(?:(?:a|an|the) )?\S+ and )", r"\1 ", text)
    text = _sub(r"\b(with|in|contains?|containing|includes?|including) either (?=\S+ or )", r"\1 ", text)
    text = _sub(r"\bmodulo\b", "mod", text)
    text = _sub(r"\bequals\b|\bequal to\b(?= \d)", "is", text)
    text = _sub(r"\bis is\b", "is", text)
    # "congruent to 1 mod 3", "leaves remainder 1 when divided by 3": both are "mod 3 is 1"
    text = _sub(r"\b(?:(?:that|which) )?(?:(?:is|are) )?(?:congruent|equivalent) to (\d+) ?\(? ?mod (\d+)\b\)?",
                r"mod~ \2 is \1", text)
    text = _sub(r"\b(?:(?:that|which) )?(?:leaves?|leaving|gives?|giving|has|have|having|with) (?:(?:a|the) )?"
                r"remainder (?:of )?(\d+) (?:(?:when|if|after) (?:(?:it is|they are|being) )?divided by"
                r"|on (?:being )?divi(?:ded|sion) by|(?:after|upon) division by) (\d+)\b", r"mod~ \2 is \1", text)
    text = _sub(r"\b(even|odd) numbers of (?=(?:zeroe?s|ones|symbols|characters|letters|digits|bits|chars|[0-9a-z]'?s|\u00a7\d+\u00a7)(?![\w])|(?:[0-9a-z]|\u00a7\d+\u00a7)(?=$| and\b| or\b))", r"\1 number of ", text)
    # "containing 00 as a suffix" is "ending with 00"
    text = _sub(r"\b(contains?|containing) (\u00a7\d+\u00a7|[0-9a-z]+) as (?:(?:a|an|the|its) )?(prefix|suffix)\b",
                lambda m: f"{_AS_VERB[m[3].lower()][m[1].lower()]} with {m[2]}", text)
    text = _sub(r"\b(as (?:(?:a|an|the|its) )?(?:prefix|suffix)) and (?=\S+ as )", r"\1 and with ", text)
    # "two 0s, not necessarily consecutive" only stresses what a count already means
    text = _sub(r"\b((?:at least|at most|exactly) (?:\d+|one|two|three|four|five) (?:zeroe?s|ones|[0-9a-z]'?s)),?"
                r" \(?not necessarily (?:consecutive|adjacent|together|contiguous)\)?", r"\1", text)
    text = _sub(r"\b(two|three|2|3) ((?:zeroe?s|ones|[0-9a-z]'?s)) (?:next to each other|adjacent to each other"
                r"|side by side)\b", r"\1 consecutive \2", text)
    text = _sub(r"\b(two|three|2|3) adjacent (?=(?:zeroe?s|ones|[0-9a-z]'?s)(?![\w]))", r"\1 consecutive ", text)
    # "one pair of consecutive 1s" is one occurrence of 11
    text = _sub(r"\b(at least|at most|exactly) (\d+|one|two|three|four|five) pairs? of (?:consecutive|adjacent) "
                r"(zeroe?s|ones|[0-9a-z]'?s)(?![\w])",
                lambda m: f"{m[1]} {m[2]} occurrences of " + 2 * {"z": "0", "o": "1"}.get(
                    m[3][0].lower() if len(m[3].rstrip("s'")) > 1 else "", m[3][0]), text)
    # kept apart from "every", which the subject of a sentence swallows
    text = _sub(r"\b(every|each) (?=(?:occurrence of )?(?:\u00a7\d+\u00a7|zero|one|[0-9]+|[abc]+|[a-z])(?:'s)? "
                r"(?:is |must be )?(?:immediately |directly )?followed\b)", r"\1~ ", text)
    text = _sub(r"\blength (?:is )?(?:other than|not (?:equal to|is)) (?=\d)", "length is not ", text)
    place = r" as (?:(?:a|an|the|its) )?\S+ (?:symbol|letter|character|digit|bit)"
    text = _sub(rf"\b((?:with|has|have|having) [0-9a-z]{place}(?: from (?:the )?end)?) and (?=[0-9a-z]{place})",
                r"\1 and with ", text)
    text = _sub(r"\b(?:with|has|have|having) (\u00a7\d+\u00a7|[0-9a-z]+) as (?:(?:a|an|the|its) )?(prefix|suffix)\b",
                r"with \2 \1", text)
    text = _sub(r"\b(?:with|has|have|having) ([0-9a-z]|\u00a7\d+\u00a7) as (?:(?:a|an|the|its) )?"
                r"((?:first|last|second|third|fourth|fifth|sixth|seventh|eighth|[2-8](?:nd|rd|th)|penultimate)"
                r"(?:(?: to)?[- ]last)? (?:symbol|letter|character|digit|bit)"
                r"(?: from (?:the )?(?:(?:right|left) )?(?:end|right|last|start|left|beginning))?)\b",
                r"with \2 is \1", text)
    text = _sub(r"\b(?:whose )?(?:the )?first and (?:the )?last (symbol|letter|character|digit|bit)s? (?:are )?"
                r"(?P<how>the same|same|equal|identical|different)\b",
                lambda m: f"start and end with the {'different' if m['how'].lower() == 'different' else 'same'} {m[1]}",
                text)
    # "contains 00 as a substring" is "contains substring 00"
    text = _sub(r"(?<!start )(?<!starts )(?<!starting )(?<!begin )(?<!begins )(?<!beginning )(?<!end )(?<!ends )"
                r"(?<!ending )\b(contains?|containing|includes?|including|has|have|having|with|without|excluding)( no)? "
                r"(\u00a7\d+\u00a7|[0-9]+|[abc]+) as (?:a )?sub-?string\b", r"\1\2 substring \3", text)
    # "the number of 1s is 2 or more": the number is named, so this can only compare it
    for words, meaning in (("more", "at least"), ("less|fewer", "at most")):
        text = _sub(rf"\b(number of \S+ (?:is )?)({_NUM}) or (?:{words})(?=$| and\b| or\b)",
                    rf"\1{meaning} \2", text)
    text = _sub(r"\bgreater than or is\b|\bgreater than or equal to\b", "at least", text)
    text = _sub(r"\b(?:less|fewer) than or is\b|\b(?:less|fewer) than or equal to\b", "at most", text)
    text = _sub(r"\b(?:no|not) more than\b", "at most", text)
    text = _sub(r"\b(?:no|not) (?:less|fewer) than\b", "at least", text)
    text = _sub(r"\bgreater than\b|\blonger than\b", "more than", text)
    text = _sub(r"\bshorter than\b|\bless than\b", "fewer than", text)
    text = _sub(r"\blonger\b(?= than)", "more", text)
    unit = r"(?= (?:consecutive|characters?|symbols?|letters?|digits?|bits?|occurrences?|ones?\b|zeroe?s?\b|\u00a7|[0-9a-z]'?s?\b))"
    text = _sub(rf"(?<!least )(?<!most )\b({_NUM}) or more\b{unit}", _count_range("at least"), text)
    text = _sub(rf"(?<!least )(?<!most )\b({_NUM}) or (?:fewer|less)\b{unit}", _count_range("at most"), text)
    # Ranges contain "and", so they are folded into one token before splitting.
    text = _sub(rf"\b(?:between|from) ({_NUM}) (?:and|to) ({_NUM})\b", r"<\1:\2>", text)
    text = _sub(r"\b(?:in )?(?:the )?range \[ ?(\d+) ?, ?(\d+) ?\]", r"<\1:\2>", text)
    text = _sub(r"\bbut not\b", "and not", text)
    text = _sub(r",? \bbut\b ", " and but ", text)
    # "the number of a plus the number of b, mod 3, is 2"
    text = _sub(r", (mod~? \d+), ", r" \1 ", text)
    text = _sub(r"\btotal (?=length\b)", "", text)
    # before the split on "and": the difference is one quantity
    text = _sub(r"\b(?:the )?difference between ((?:the )?number of \S+) and ((?:the )?number of \S+)"
                r"(?= (?:is )?(?:even|odd|divisible|(?:a )?multiple)\b)", r"\1 minus \2", text)
    text = _sub(rf"\blength (?:of )?({_NUM}) to ({_NUM})\b", r"length <\1:\2>", text)
    text = _sub(r", ?(and|or)\b", r" \1", text)
    return _tidy(text)


_LEAD_IN = (
    r"^(?:please )?"
    r"(?:(?:design|construct|build|create|make|generate|draw|write|give me|show me|i want|i need)\b ?)?"
    r"(?:(?:a |an |the )?(?:minimal |deterministic |complete )?"
    r"(?:dfa|deterministic finite automaton|finite automaton|finite state machine|automaton|state machine|machine)\b,? ?)?"
    r"(?:(?:that|which|to|for)\b ?)?"
    r"(?P<only_first>only (?=(?:accepts?|recogni[sz]es?|matches) ))?"
    r"(?:(?:accepts?|accepting|recogni[sz]es?|recogni[sz]ing|matches|matching)\b ?)?"
    r"(?P<only>only )?"
    r"(?:(?:the )?(?:language|set) )?"
    r"(?:(?:consisting )?of (?=(?:(?:all|the|every|binary|ternary|octal|decimal|hexadecimal|hex|odd|even|non-?empty|empty) )*"
    r"(?:strings?|words?|inputs?|numbers?(?! of)|integers?|sequences?|multiples of)\b))?"
)

# "only" may be read past in one case: it limits which strings are accepted, so the
# condition that follows is unchanged. "only contains 1s" is about the symbols.
_ONLY_LIMITS_THE_SET = (
    r"(?:(?:the|those|all|any|binary|ternary|octal|decimal|hexadecimal|hex|odd|even|non-?empty|empty) )*"
    r"(?:strings?|words?|inputs?|numbers?(?! of)|integers?|sequences?|multiples of)(?![\w-])"
    r"|those (?:that|which|with|without|starting|beginning|ending|containing)\b"
    r"|(?:of )?(?:even|odd) length\b"
    r"|(?:starts?|starting|begins?|beginning|ends?|ending|terminates?|terminating) "
    r"(?:(?:and|or) (?:starts?|starting|begins?|beginning|ends?|ending) )?(?:with|in)\b"
)
# "only strings with 0s" may mean strings made of nothing but 0s
_WITH_A_BARE_PLURAL = r"\b(?:with|(?<!not )containing|has|have|having) (?:zeroe?s|ones|(?:[0-9a-z]|\u00a7\d+\u00a7)'?s)(?=$| and\b| or\b)"
_AMBIGUOUS_ONLY = ("\"only\" here may mean that every symbol is the one named. For that, say what must not appear, "
                   "for example \"does not contain 0\". To limit which strings are accepted, say "
                   "\"only strings that ...\".")


def _check_only(body: str) -> None:
    if not re.match(_ONLY_LIMITS_THE_SET, body, re.I) or re.search(_WITH_A_BARE_PLURAL, body, re.I):
        _fail(_AMBIGUOUS_ONLY)


_VERB_WITH = r"(?:starts?|starting|begins?|beginning|initiates?|initiating|ends?|ending|terminates?|terminating) (?:with|in)\b"

_SUBJECT = (
    r"^(?:(?:all|the|every|each|any|those|a|an) )*"
    r"(?:(?P<base>binary|ternary|octal|decimal|hexadecimal|hex) )?"
    r"(?:(?P<noun>strings?|words?|inputs?|sequences?|numbers?(?! of)|integers?)(?![\w-]) ?)?"
    r"(?:(?:that|which|where|whose|such that|in which) )?"
    r"(?:(?:the )?(?:strings?|inputs?|words?|it|they) )?"
    r"(?:(?:the|its) )?"
)


def _prefix_of(pattern: str, text: str) -> "re.Match[str]":
    """Match a pattern whose parts are all optional, so that it always matches."""
    match = re.match(pattern, text, re.I)
    if match is None:
        raise NotUnderstood("The request could not be read.")
    return match


# ---------------------------------------------------------------------------
# Clauses
# ---------------------------------------------------------------------------

@dataclass
class Atom:
    kind: str                      # STARTS, ENDS, CONTAINS, ... or a BARE_* placeholder
    negated: bool = False
    exception: bool = False        # "except the empty string"
    then: str = ""                 # the second symbol or pattern of a rule about order
    pattern: str = ""              # pattern or counted symbol
    detail: str = ""               # a comparison of counts, as core.counts writes it
    low: Optional[int] = None
    high: Optional[int] = None
    base: Optional[str] = None     # alphabet implied by "binary numbers ..."
    cmp: Optional[str] = None      # the comparison word of a count, "at least" etc.
    explicit_not: bool = False     # the wording said "not", "no", "without" ...
    prep: bool = False             # "starts with" / "ends in": "with X" can continue it
    weak: Optional[str] = None     # "with X" / "has X": may continue an earlier verb
    unit: Optional[str] = None     # "the same letter", "the same symbol"
    decimal_value: bool = False    # "decimal" described the number, no base was given
    noun: str = ""                 # "substring", "letter" ... written before the pattern
    of_numbers: bool = False       # the strings were called numbers
    article: bool = False          # a bare object written as "a 11"
    loose_run: bool = False        # "consecutive 'ab'" without saying how many times
    # How the clause was worded. A later clause may only leave out what this settles.
    verb: str = ""                 # the verb it starts with, "" if it has none
    form: str = ""                 # "named" (number of 1s), "listed" (two 1s), "adjective" (even number of 1s)
    names_value: bool = False      # it says whose divisibility it means
    own_subject: bool = False      # it names strings of its own: "or strings with ..."
    leading_not: bool = False      # it was negated by a "not" or "never" in front
    never: bool = False            # ... and the word was "never"
    appears: bool = False          # worded "1s appear ...", with the symbol as the subject


# "is" is a word, never the plural of the letter i.
_SYM = r"(?!is\b)(?P<sym>\u00a7\d+\u00a7|zeroe?(?=s)|zero|one|[0-9A-Za-z])(?:'?s)?"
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
_PLURAL = r"(?!is\b)(?P<sym>\u00a7\d+\u00a7|zeroe?|one|[0-9A-Za-z])'?s"
_SAME = r"(?:ends?|ending) (?:with |in )?(?:the )?same (?P<unit>symbol|letter|character|digit|bit)"
_MULTIPLE = r"(?:evenly )?(?:divisible by|(?:a )?multiples? of)"
# a pattern of two or more symbols, whose occurrences can be counted
_LONG_PAT = r"(?P<pat>\u00a7\d+\u00a7|[0-9]{2,}|[abc]{2,})"
_WORD = r"(?:\u00a7\d+\u00a7|zero|one|[0-9]+|[abc]+|[A-Za-z])"
# one symbol, named or in the plural, for the rules that speak of two
_ONE = r"(?:\u00a7\d+\u00a7|zeroe?(?=s)|zero|one|[0-9a-z])"
_MANY = r"(?:\u00a7\d+\u00a7|zeroe?(?=s)|one(?=s)|[0-9a-z])"
_A_BASE = r"(?:binary|ternary|octal|decimal|hexadecimal|hex)"
_PLACES = {"second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
           "2nd": 2, "3rd": 3, "4th": 4, "5th": 5, "6th": 6, "7th": 7, "8th": 8, "penultimate": 2}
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


# sums of counts: "the number of a plus twice the number of b"
_TERM = rf"(?:(?:twice|thrice|{_NUM} times) )?(?:the )?number of {_ONE}(?:'?s)?"
_SUM = rf"{_TERM}(?: (?:plus|minus) {_TERM})*"
_ONE_TERM = (rf"(?:(?P<sign>plus|minus) )?(?:(?P<mult>twice|thrice|{_NUM}(?= times))(?: times)? )?"
             rf"(?:the )?number of (?P<sym>{_ONE})(?:'?s)?")
_COMPARE_WORDS = {"": "=", "equal to": "=", "the same as": "=", "exactly": "=", "fewer than": "<",
                  "more than": ">", "at least": ">=", "at most": "<="}
_TAIL = (rf"(?:(?P<parity>even|odd)|{_MULTIPLE} (?P<k>\d+)"
         rf"|(?:(?P<op>equal to|the same as|exactly|fewer than|more than|at least|at most) )?(?P<right>.+))")
_ENDLESS_COUNTS = ("Comparing counts themselves is not a regular language, so no DFA exists for it. Comparing their "
                   "remainders is: try \"number of a mod 3 is less than number of b mod 3\".")


def _form(text: str) -> str:
    """Which way a count is worded. Only the same wording can be left out next time."""
    verb = rf"(?:{_CONTAINS_VERB} )?"
    if re.match(rf"{verb}(?:(?:a|an|the) )?(?:(?:number|count|amount|quantity) of|# of)\b", text, re.I):
        return "named"
    if re.match(rf"{verb}{_CMP} {_N} ", text, re.I):
        return "listed"
    if re.match(rf"{verb}(?:an? )?(?:even|odd) (?:number|count|amount|quantity) of\b", text, re.I):
        return "adjective"
    return ""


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
        return Atom(kind, pattern=symbol or "", low=r, high=k)

    def affix(self, kind: str, match) -> Atom:
        found = match.groupdict()
        return Atom(kind, pattern=self.text_of(match["pat"]), noun=(found.get("noun") or "").strip().lower(),
                    article=bool(found.get("art")))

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
            if m.string.lower().startswith("of "):
                _fail("\"of\" before a count can mean strings made only of that symbol. Say \"with\" or "
                      "\"containing\" to count it.")
            if low is None and high is None:
                low, high = self.bounds(m.groupdict().get("cmp"), self.number(m["n"]))
            if low == 0 and high is None and not re.match(_CONTAINS_VERB, m.string, re.I):
                _fail("\"At least 0\" without \"with\" or \"containing\" can mean strings made only of that symbol, "
                      "which is not supported.")
            return Atom("COUNT", pattern=self.symbol(m["sym"]), low=low, high=high, cmp=m.groupdict().get("cmp"))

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
            written = m.groupdict().get("pat") or m["sym"]
            pattern = self.text_of(written)
            times_in_a_row = self.number(m["run"] or "two")
            if len(pattern) > 1 and len(set(pattern)) == 1:
                _fail(f"'consecutive {pattern}' is ambiguous. Say \"does not contain {pattern}\" or name one symbol.")
            if times_in_a_row < 2 or times_in_a_row * len(pattern) > MAX_PATTERN_LENGTH:
                _fail("This run of consecutive symbols is not supported.")
            if len(pattern) > 1 and not written.startswith("\u00a7"):
                _fail(_substring_or_run(pattern))
            return Atom("CONSECUTIVE", pattern=pattern * times_in_a_row, loose_run=len(pattern) > 1 and not m["run"])

        def bare_bound(m):
            low, high = self.bounds(m["cmp"], self.number(m["n"]))
            return Atom("BARE_BOUND", low=low, high=high)

        def at_place(m):
            last = bool(m["last"]) or m["ord"].lower() == "penultimate"
            edge = (m["edge"] or "").lower()
            if last and edge:
                _fail("Say where to count from only once, for example \"third symbol from the end\".")
            # "from the left end" counts from the start
            from_end = last or (edge in ("end", "right", "last") and (m["side"] or "").lower() != "left")
            return Atom("SYMBOL_AT_END" if from_end else "SYMBOL_AT", pattern=self.symbol(m["sym"]),
                        low=_PLACES[m["ord"].lower()])

        def occurrences(m):
            if len(self.text_of(m["pat"])) < 2:
                return None             # one symbol is counted by the rules for symbols
            word = m.groupdict().get("w")
            low, high = self.bounds(m["cmp"], self.number(word or m["n"]))
            if low == 0 and high is None:
                _fail("Every string has at least 0 occurrences. Say what you want to require.")
            return Atom("OCCURS", pattern=self.text_of(m["pat"]), low=low, high=high, cmp=m["cmp"])

        def followed(m):
            return Atom("FOLLOWED", pattern=self.text_of(m["x"]), then=self.text_of(m["y"]))

        def in_order(kind):
            def build(m):
                first, second = self.symbol(m["x"]), self.symbol(m["y"])
                if first == second:
                    _fail("Name two different symbols.")
                return Atom(kind, pattern=first, then=second)
            return build

        def max_run(m):
            return Atom("MAX_RUN", pattern=self.symbol(m["sym"]), low=self.number(m["k"]))

        def long_run(m):
            length = self.number(m["k"])
            if length == 0:
                _fail("A run has at least one symbol.")
            return Atom("CONTAINS", pattern=self.symbol(m["sym"]) * length)

        def difference(m):
            divisor = self.number(m["n"])
            if divisor == 0:
                _fail("Nothing is divisible by 0.")
            first, second = self.symbol(m["x"]), self.symbol(m["y"])
            if first == second:
                _fail("Name two different symbols.")
            return Atom("DIFF", pattern=first, then=second, high=divisor)

        def digit_sum(m):
            if m["n"]:
                atom = self.mod("DIGIT_SUM", m["n"], "0")
            elif m["k"]:
                atom = self.mod("DIGIT_SUM", m["k"], m["r"])
            else:
                atom = Atom("DIGIT_SUM", low=int(m["p"].lower() == "odd"), high=2)
            return atom

        def value_bound(m):
            low, high = self.bounds(m["cmp"], self.number(m["n"]))
            return Atom("VALUE_BOUND", low=low, high=high, base=m["nbase"])

        def remainder(m):
            atom = self.mod("REMAINDER", m["k"], m["r"])
            atom.base = m["nbase"]
            return atom

        def weights(text):
            found = []
            for term in re.finditer(_ONE_TERM, text, re.I):
                mult = (term["mult"] or "").lower()
                weight = 3 if mult == "thrice" else self.number(mult) if mult else 1
                found.append((self.symbol(term["sym"]), -weight if (term["sign"] or "").lower() == "minus" else weight))
            if len({symbol for symbol, _ in found}) != len(found):
                _fail("Name each symbol once in a sum of counts.")
            return tuple(found)

        def modulus(text):
            value = self.number(text)
            if value == 0:
                _fail("A remainder modulo 0 is not defined.")
            return value

        def compare(m):
            tail = re.fullmatch(_TAIL, m["tail"], re.I)
            if not tail:
                return None
            left = weights(m["left"])
            plain = len(left) == 1 and left[0][1] == 1
            k = modulus(m["m"]) if m["m"] else None
            right, number, op = None, 0, "="
            if tail["parity"] or tail["k"]:
                # one count, or a difference divisible by n, has a rule of its own
                if k or len(left) < 2 or (tail["k"] and [w for _, w in left] == [1, -1]):
                    return None
                k = modulus(tail["k"]) if tail["k"] else 2
                number = int((tail["parity"] or "").lower() == "odd")
            else:
                if not (m["verb"] or tail["op"]):
                    return None
                op = _COMPARE_WORDS[(tail["op"] or "").lower()]
                other = re.fullmatch(rf"(?P<sum>{_SUM})(?: mod~? (?P<m>\d+))?", tail["right"], re.I)
                if other:
                    if not (k and other["m"]):
                        _fail(_ENDLESS_COUNTS)
                    right = counts.Side(weights(other["sum"]), modulus(other["m"]))
                else:
                    if not (k and re.fullmatch(_NUM, tail["right"], re.I)) or (plain and op == "="):
                        return None
                    number = self.number(tail["right"])
                    if number >= k:
                        _fail(f"A remainder after dividing by {k} must be smaller than {k}.")
            comparison = counts.Comparison(counts.Side(left, k), op, right, number)
            named = [symbol for symbol, _ in left + (right.weights if right else ())]
            return Atom("COMPARE", pattern="".join(dict.fromkeys(named)), detail=counts.encode(comparison))

        def product_of(m):
            first, second = self.symbol(m["x"]), self.symbol(m["y"])
            if first == second:
                _fail("Name two different symbols.")
            return Atom("TIMES", pattern=first, then=second, low=int(m["p"].lower() == "odd"))

        return [
            # sums and comparisons of counts
            (rf"{_HAVE}(?P<left>{_SUM})(?: mod~? (?P<m>\d+))? (?P<verb>is )?(?P<tail>.+)", compare),
            (rf"{_HAVE}(?:the )?number of (?P<x>{_ONE})(?:'?s)? times (?:the )?number of (?P<y>{_ONE})(?:'?s)? "
             rf"(?:is )?(?P<p>even|odd)", product_of),
            # order of symbols
            (rf"(?:every~|each~) (?:occurrence of )?(?P<x>{_WORD})(?:'s)? (?:is |must be )?(?:immediately |directly )?"
             rf"followed (?:immediately |directly )?by (?:(?:a|an|the) )?(?P<y>{_WORD})", followed),
            (rf"(?:(?:all|every) (?:of )?(?:the )?)?(?P<x>{_MANY})'?s (?:(?:come|appear|occur) before|precede) "
             rf"(?:(?:all|any) (?:of )?(?:the )?)?(?P<y>{_MANY})'?s", in_order("ORDERED")),
            # "all a come before all b": the singular says it only with "all" on both sides
            (rf"all (?:of )?(?:the )?(?P<x>{_MANY})(?:'?s)? (?:(?:come|appear|occur) before|precede) "
             rf"all (?:of )?(?:the )?(?P<y>{_MANY})(?:'?s)?", in_order("ORDERED")),
            # runs
            (rf"{_HAVE}at most (?P<k>two|three|[2-9]) consecutive {_SYM}", max_run),
            (rf"{_HAVE}(?:a )?(?:run|block) of at least (?P<k>{_NUM}) (?:consecutive )?{_SYM}", long_run),
            # two counts, and the sum of the digits
            (rf"{_HAVE}(?:the )?number of (?P<x>{_ONE})(?:'?s)? minus (?:the )?number of (?P<y>{_ONE})(?:'?s)? "
             rf"(?:is )?{_MULTIPLE} {_N}", difference),
            (rf"(?:(?:have|has|having|with) )?(?:(?:a|the) )?(?:sum of (?:(?:the|its|all) )?(?:digits|symbols|bits)"
             rf"|digit[- ]sum)(?: (?:in|of) (?:the )?(?:string|word))? (?:is )?"
             rf"(?:{_MULTIPLE} {_N}|mod~? (?P<k>\d+)(?: is)? (?P<r>\d+)|(?P<p>even|odd))", digit_sum),
            # the size of the value
            (rf"(?:(?:is|are) )?(?:(?:(?:have|has|having|with) )?(?:(?:a|the) )?(?:(?P<nbase>{_A_BASE}) )?"
             rf"(?:(?:numeric|integer) )?value )?(?:is )?{_CMP} {_N}", value_bound),
            (r"(?:(?:is|are) )?(?:a )?powers? of (?:2|two)", lambda m: Atom("POWER")),
            (rf"(?:(?:have|has|having|with) )?(?:an? )?(?P<p>even|odd) digit[- ]sum",
             lambda m: Atom("DIGIT_SUM", low=int(m["p"].lower() == "odd"), high=2)),
            # how often a longer pattern occurs
            (rf"{_HAVE}{_CMP} {_N} (?:occurrences?|copies) of {_ART}{_NOUN}{_LONG_PAT}", occurrences),
            (rf"{_CONTAINS_VERB} {_ART}{_NOUN}{_LONG_PAT} {_CMP} (?:{_N} times|(?P<w>once|twice))", occurrences),
            # length
            (rf"{_HAVE}{length}(?: of)?(?: is)?(?: {_CMP})? {_N}(?: {_UNIT})?", length_atom),
            (rf"{_HAVE}(?:(?:a|the) )?(?:minimum|min) length(?: of| is)? {_N}(?: {_UNIT})?",
             lambda m: length_atom(m, low=self.number(m["n"]))),
            (rf"{_HAVE}(?:(?:a|the) )?(?:maximum|max) length(?: of| is)? {_N}(?: {_UNIT})?",
             lambda m: length_atom(m, high=self.number(m["n"]))),
            (rf"{_HAVE}{_CMP} length {_N}", length_atom),
            (r"(?:(?:is|are) )?(?P<non>non-?)?empty",
             lambda m: Atom("LENGTH", low=1) if m["non"] else Atom("LENGTH", low=0, high=0)),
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
            (rf"{_HAVE}{length} mod~? (?P<k>\d+)(?: is)? (?P<r>\d+)",
             lambda m: self.mod("LENGTH_MOD", m["k"], m["r"])),
            # counting one symbol
            (rf"{_HAVE}(?:an? )?{parity} (?:number|count|amount|quantity) of {_SYM}",
             lambda m: Atom("PARITY", pattern=self.symbol(m["sym"]), low=int(m["p"].lower() == "odd"))),
            (rf"{_SYM} (?:appears?|occurs?) (?:an? )?{parity} number of times",
             lambda m: Atom("PARITY", pattern=self.symbol(m["sym"]), low=int(m["p"].lower() == "odd"), appears=True)),
            (rf"{_HAVE}{number_of} {_SYM}(?: is)? {parity}",
             lambda m: Atom("PARITY", pattern=self.symbol(m["sym"]), low=int(m["p"].lower() == "odd"))),
            (rf"{_HAVE}{number_of} {_SYM}(?: is)? {_MULTIPLE} {_N}",
             lambda m: self.mod("COUNT_MOD", m["n"], "0", self.symbol(m["sym"]))),
            (rf"{_HAVE}{count_of} mod (?P<k>\d+)(?: is)? (?P<r>\d+)",
             lambda m: self.mod("COUNT_MOD", m["k"], m["r"], self.symbol(m["sym"]))),
            # "leaves remainder" speaks of a count only where the count is named
            (rf"{_HAVE}(?:{number_of} |# of ){_SYM}(?: count)? mod~ (?P<k>\d+)(?: is)? (?P<r>\d+)",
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
            (rf"{_HAVE}a multiple of {_N} {_PLURAL}",
             lambda m: self.mod("COUNT_MOD", m["n"], "0", self.symbol(m["sym"]))),
            (rf"{_HAVE}(?:an? )?{parity} {_PLURAL}",
             lambda m: Atom("PARITY", pattern=self.symbol(m["sym"]), low=int(m["p"].lower() == "odd"))),
            # the symbol at one place
            (rf"{_HAVE}(?:(?:the|its) )?(?P<ord>{'|'.join(_PLACES)})(?P<last>(?: to)?[- ]last)? "
             rf"(?:symbol|letter|character|digit|bit)"
             rf"(?: from (?:the )?(?:(?P<side>right|left) )?(?P<edge>end|right|last|start|left|beginning))? is {_SYM}",
             at_place),
            # the remainder of the value
            (rf"(?:(?:have|has|having|with) )?(?:(?:a|the) )?(?:(?P<nbase>binary|ternary|octal|decimal|hexadecimal|hex) )?"
             rf"(?:(?:numeric |integer )?value )?(?:is )?mod~? (?P<k>\d+) is (?P<r>\d+)", remainder),
            (r"(?:except|other than) (?:for )?(?:the )?empty (?:string|word)", lambda m: Atom("LENGTH", low=1, exception=True)),
            (rf"{_PAT} (?:appears?|occurs?)(?: at least once)?",
             lambda m: Atom("CONTAINS", pattern=self.text_of(m["pat"]), appears=True)),
            (r"(?:ends?|ending) (?:with |in )?(?:the |a )?different (?P<unit>symbol|letter|character|digit|bit)s?",
             lambda m: Atom("BARE_DIFFERENT", unit=m["unit"].lower())),
            # divisibility of the value
            (rf"(?:(?:is|are) )?(?:(?:represents?|representing|encodes?|encoding) )?"
             rf"(?:(?:a|an|the) )?(?:(?P<nbase>binary|ternary|octal|decimal|hexadecimal|hex) )?"
             rf"(?:(?:numbers?|integers?|values?) )?(?:(?:that|which) )?(?:(?:is|are) )?{_MULTIPLE} {_N}",
             divisible),
            # product of the digits
            (rf"(?:(?:have|has|having|with) )?(?:(?:a|an|the) )?product(?: of (?:(?:the|all|its) )?(?:digits|symbols))?"
             rf"(?: is)? {parity}",
             lambda m: Atom("PRODUCT", low=int(m["p"].lower() == "odd"))),
            (rf"(?:(?:have|has|having|with) )?(?:(?:a|an) )?{parity} product(?: of (?:(?:the|all|its) )?(?:digits|symbols))?",
             lambda m: Atom("PRODUCT", low=int(m["p"].lower() == "odd"))),
            # runs
            (rf"(?:{_CONTAINS_VERB} )?(?:any )?(?:at least )?(?:(?P<run>two|three|2|3) )?"
             rf"(?:consecutive|adjacent) (?:{_PAT}|{_SYM})", consecutive),
            (rf"(?:{_CONTAINS_VERB} )?(?:any )?(?:at least )?(?P<run>two|three|2|3) {_SYM} in a row", consecutive),
            # first and last symbol equal
            (rf"{_SAME}", lambda m: Atom("BARE_SAME", unit=m["unit"].lower())),
            (rf"{_SAME} (?:that |as )?(?:it )?(?:starts?|begins?)(?: with)?",
             lambda m: Atom("SAME_ENDS", unit=m["unit"].lower())),
            # prefix, suffix, substring
            (rf"{_START_VERB} {_ART}(?P<noun>{_NOUN}){_PAT}", lambda m: self.affix("STARTS", m)),
            (rf"{_END_VERB} {_ART}(?P<noun>{_NOUN}){_PAT}", lambda m: self.affix("ENDS", m)),
            (rf"{_CONTAINS_VERB} (?:any )?{_ART}{_NOUN}{_PAT}", lambda m: self.affix("CONTAINS", m)),
            (rf"{_CONTAINS_VERB} (?:any )?{_SYM}",
             lambda m: Atom("CONTAINS", pattern=self.symbol(m["sym"]))),
            # fragments that borrow their other half from a neighbouring clause
            (r"(?:starts?|starting|begins?|beginning)", lambda m: Atom("BARE_START")),
            (r"(?:ends?|ending)", lambda m: Atom("BARE_END")),
            (rf"{_CMP} {_N}", bare_bound),
            (rf"(?P<art>(?:(?:a|an|the) )?)(?P<noun>{_NOUN}){_PAT}", lambda m: self.affix("BARE_OBJECT", m)),
            (rf"{_N} {_PLURAL}",
             lambda m: Atom("BARE_COUNT", pattern=self.symbol(m["sym"]), low=self.number(m["n"]))),
            (rf"{_ART}{_PLURAL}", lambda m: Atom("BARE_PLURAL", pattern=self.symbol(m["sym"]))),
        ]

    # -- one clause -------------------------------------------------------
    def parse(self, clause: str) -> Atom:
        original = clause

        everything = re.fullmatch(
            r"(?:all|any|every) (?:possible )?(?:(binary|ternary|octal|decimal|hexadecimal|hex) )?(?:strings?|words?)",
            clause, re.I)
        if everything:
            # Only with a stated alphabet; _alphabet() checks that.
            return Atom("EVERYTHING", base=everything[1])
        if re.fullmatch(r"(?:(?:the|only) )*empty (?:string|word)(?: only)?", clause, re.I):
            return Atom("LENGTH", low=0, high=0)
        if re.fullmatch(r"non-?empty(?: (?:binary )?(?:strings?|words?))?", clause, re.I):
            return Atom("LENGTH", low=1)
        numbers = re.fullmatch(r"(?:(?:all|the) )?(odd|even) (?:(binary|ternary|octal|decimal|hexadecimal|hex) )?numbers?", clause, re.I)
        if numbers:
            return self._parity_of_value(numbers[1], numbers[2])

        subject = _prefix_of(_SUBJECT, clause)
        base, noun = subject["base"], (subject["noun"] or "").lower()
        text = clause[subject.end():]

        nothing_before = re.fullmatch(rf"no (?P<x>{_ONE})(?:'s)? (?:comes|appears|occurs) before "
                                      rf"(?:(?:a|an|any) )?(?P<y>{_ONE})(?:'s)?", text, re.I)
        if nothing_before:
            first, second = self.symbol(nothing_before["x"]), self.symbol(nothing_before["y"])
            if first == second:
                _fail("Name two different symbols.")
            return Atom("PRECEDES", pattern=first, then=second, negated=True, verb="no")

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
            elif without:
                rest = text[without.end():]
                text = rest if re.match(r"(?:prefix|suffix)\b", rest, re.I) else f"contains {rest}"
        inner = re.search(r"\b(is|are) (?:not|never)\b", text, re.I)
        if inner:
            if negated:
                _fail("A double negative is ambiguous. Please state the condition positively.")
            negated, text = True, text[:inner.start()] + inner[1] + text[inner.end():]

        if re.fullmatch(r"(?:(?:is|are) )?(?:(?:a|an) )?palindromes?", text, re.I):
            return Atom("PALINDROME", negated=negated, explicit_not=negated)

        if noun.startswith("number"):
            value_parity = re.fullmatch(r"(?:is |are )?(odd|even)", text, re.I)
            if value_parity:
                atom = self._parity_of_value(value_parity[1], base)
                atom.negated ^= negated
                atom.explicit_not = negated
                return atom

        for pattern, build in self.rules():
            match = re.fullmatch(pattern, text, re.I)
            if match:
                atom = build(match)
                if atom is None:
                    continue
                # "at least 3" is about a value only where the sentence speaks of numbers
                if atom.kind == "VALUE_BOUND" and not (noun.startswith(("number", "integer"))
                                                       or re.search(r"\bvalue\b", text, re.I)):
                    continue
                # A borrowed object must be bare: "only a" is not the same as "a".
                if (atom.kind in ("BARE_OBJECT", "BARE_COUNT", "BARE_PLURAL")
                        and subject[0].strip().lower() not in ("", "a", "an", "the")):
                    break
                atom.negated = atom.explicit_not = negated
                atom.leading_not = bool(prefix)
                atom.never = prefix is not None and prefix[0].lower().startswith("never")
                verb = re.match(rf"{_CONTAINS_VERB}\b", text, re.I)
                atom.verb = verb[0].lower() if verb else "no" if no_after_verb or without else ""
                atom.form = _form(text)
                if atom.kind in ("LENGTH", "LENGTH_MOD"):
                    unit = re.search(r"\b(letter|digit|bit)s?\b", text, re.I)
                    atom.unit = unit[1].lower() if unit else None
                # only "no consecutive '01'" is a settled way to say "never 0101"
                if atom.loose_run and not (no_after_verb or without):
                    _fail(_substring_or_run(atom.pattern[:len(atom.pattern) // 2]))
                if atom.kind in ("DIVISIBLE", "REMAINDER", "VALUE_BOUND", "POWER", "DIGIT_SUM"):
                    self._number_base(atom, base, noun)
                else:
                    atom.base = atom.base or base
                atom.of_numbers = noun.startswith(("number", "integer"))
                if atom.kind in ("STARTS", "ENDS"):
                    atom.prep = bool(re.match(_VERB_WITH, text, re.I))
                own_subject = noun or re.search(r"\b(?:that|which|it|they|where|whose)\b", subject[0], re.I)
                if atom.kind == "CONTAINS" and not own_subject and not no_after_verb:
                    atom.weak = self._weak_verb(text)
                return atom

        shown = _restore(original, self.quoted)
        shown = shown if len(shown) <= 60 else shown[:57] + "..."
        raise NotUnderstood(f"I could not understand \"{shown}\". {_EXAMPLES}")

    @staticmethod
    def _weak_verb(text: str) -> Optional[str]:
        """"with 11" and "has 11" can repeat an earlier verb ("ends with 00 or with 11")."""
        match = re.match(rf"(?P<verb>with|has|have|having) (?:any )?(?P<art>(?:a|an|the) )?(?P<noun>{_NOUN})"
                         r"(?P<object>\S+)", text, re.I)
        if not match:
            return None
        if match["verb"].lower() == "with":
            # "ends with zeros" means nothing on its own, so it is not carried over
            plural = re.fullmatch(r"(?:zeroe?|one|[0-9a-z])s", match["object"], re.I)
            return "with noun" if match["noun"] or plural else "with"
        if match["art"] or match["noun"] or match["object"].startswith("\u00a7"):
            return None
        return "has"

    @staticmethod
    def _number_base(atom: Atom, subject_base: Optional[str], noun: str) -> None:
        """
        Which base are the strings written in? A base stated for the strings wins.
        "decimal value" or "decimal multiples" describes the number, not the digits.
        """
        described = (atom.base or "").lower()
        strings = (subject_base or "").lower()
        if strings == "decimal" and not noun:
            described, strings = "decimal", ""
        if described == "decimal":
            atom.base, atom.decimal_value = strings or None, not strings
            return
        if described and strings and NAMED_ALPHABETS[described] != NAMED_ALPHABETS[strings]:
            _fail("The request names two different alphabets.")
        atom.base = strings or described or None

    @staticmethod
    def _parity_of_value(parity: str, base: Optional[str]) -> Atom:
        return Atom("DIVISIBLE", negated=parity.lower() == "odd", low=2, base=base)


# ---------------------------------------------------------------------------
# Whole request
# ---------------------------------------------------------------------------

def _check_not_regular(body: str) -> None:
    """Give a clear reason for common requests that no DFA can satisfy."""
    text = body[_prefix_of(_SUBJECT, body).end():]
    same = re.fullmatch(
        r"(?:(?:contains?|containing|has|have|having|with) )?(?:(?:an?|the) )?(?:equal|same) (?:number|count|amount) of "
        r"(\S+?)'?s? and (\S+?)'?s?", text, re.I)
    # The second operand must itself be a count ("number of 0s", "1s"): "the
    # number of 1s is 2" compares with a number, which a DFA can do.
    compared = re.fullmatch(
        r"(?:(?:contains?|containing|has|have|having|with) )?(?:as many (\S+?)'?s? as (\S+?)'?s?"
        r"|more (\S+?)'?s? than (?:(?:the )?number of (\S+?)'?s?|(\S)'?s)"
        r"|(?:the )?number of (\S+?)'?s? (?:is (?:equal to |the same as )?|equals |equal to )"
        r"(?:(?:the )?number of (\S+?)'?s?|(?:the )?(\S)'?s))",
        text, re.I)
    found = same or compared
    pair = [g for g in found.groups() if g] if found else []
    if len(pair) == 2 and pair[0] != pair[1] and all(len(p) == 1 or p.startswith("\u00a7") for p in pair):
        _fail("Comparing how often two symbols occur is not a regular language, so no DFA exists for it.")


def _clauses(body: str, quoted: List[str]) -> Tuple[str, List[Atom]]:
    parts = re.split(r" (and|or) ", body, flags=re.IGNORECASE)
    operators = {p.lower() for p in parts[1::2]}
    if len(operators) > 1:
        _fail("Mixing \"and\" with \"or\" is ambiguous. Please use only one of them.")
    operator = operators.pop().upper() if operators else "AND"
    texts = parts[0::2]
    if len(texts) > MAX_CONDITIONS:
        _fail(f"At most {MAX_CONDITIONS} conditions can be combined.")

    parser = _Clause(quoted)
    after_but = [t.lower().startswith("but ") for t in texts]
    texts = [t[4:] if but else t for t, but in zip(texts, after_but)]
    # these are skipped below, so the joining word has to agree with them
    for word, needed in (("either", "OR"), ("both", "AND")):
        if (operator != needed or len(texts) == 1) and any(t.lower().startswith(f"{word} ") for t in texts):
            _fail(f"\"{word}\" goes with \"{needed.lower()}\". Please use one of the two readings.")
    texts = [re.sub(r"^(?:either|both|also) ", "", t, flags=re.I) for t in texts]
    atoms = [parser.parse(t) for t in texts]
    if any(re.match(_WITHOUT_NOUN, t, re.I) for t in texts[1:]):
        _fail("\"those with\" may repeat \"starts with\" or mean containing. Say which, for example "
              "\"or contains 00\" or \"or starts with 00\".")
    for text, atom in zip(texts, atoms):
        atom.names_value = bool(re.search(_NAMES_VALUE, text, re.I))
        atom.own_subject = bool(re.match(_NEW_STRINGS, text, re.I))
    if operator == "AND" and any(re.match(_OWN_SUBJECT, t, re.I) and not re.match(_SAME_STRING, t, re.I)
                                 for t in texts[1:]):
        _fail(_TWO_SETS)
    if (operator == "AND" and re.match(_NUMBER_SET, texts[0], re.I)
            and any(re.match(_MULTIPLES_NOUN, t, re.I) for t in texts[1:])):
        _fail(_TWO_SETS)
    # "with 0s and 1s appear an even number of times": the verb may belong to both symbols
    if any(atom.appears and re.search(_ENDS_IN_A_SYMBOL, before, re.I) for before, atom in zip(texts, atoms[1:])):
        _fail("It is not clear which symbols this is about. Write each condition out, for example "
              "\"number of 0s is even and number of 1s is even\".")
    _check_follow_ons(atoms, operator)

    negated_text = None
    for text, atom, but in zip(texts, atoms, after_but):
        if negated_text and not atom.explicit_not and not but and not _stands_alone(text, negated_text, operator):
            _fail(_AMBIGUOUS_NOT)
        if atom.explicit_not:
            negated_text = text
    joined = _join(atoms, operator, parser)
    if operator == "AND" and len(joined) > 1:
        # "ending in 00 and ending in 11" lists two sets; so does "the empty string and ..."
        for kind in ("STARTS", "ENDS"):
            if sum(a.kind == kind and not a.negated for a in joined) > 1:
                _fail(_TWO_ENDS)
        if any(a.kind == "LENGTH" and a.low == 0 and a.high == 0 and not a.negated for a in joined):
            _fail(_TWO_SETS)
    return operator, joined


_AMBIGUOUS_NOT = "It is not clear how far the \"not\" reaches. Please repeat it for each condition."
_TWO_ENDS = "Listing two beginnings or endings with \"and\" is ambiguous. Did you mean \"or\"?"
_TWO_SETS = ("It is unclear whether \"and\" means both conditions at once or two sets of strings. Use \"or\" for "
             "either, or name the strings once: \"strings that start with 0 and end with 1\".")
_NO_STRING = "No string satisfies all of these conditions at once. If you meant either one, join them with \"or\"."
# A clause after "and" that names strings of its own ("... and words ending in 1").
_OWN_SUBJECT = (
    r"(?:(?:the|a|an|only|just|then) )*"
    r"(?:(?:all|those|these|every|any|each|other|others)\b"
    r"|(?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?"
    r"(?:strings?|words?|inputs?|sequences?|numbers?(?! of)|integers?)(?![\w-])(?! (?:length|len)\b)"
    r"|(?:odd|even) (?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?(?:numbers?(?! of)|integers?)\b"
    r"|(?:non-?)?empty (?:binary )?(?:strings?|words?)\b"
    r"|(?:ones|language|set) (?:that|which|of|with)\b)"
)


# "the string ends with 1" is about the string already being described.
_SAME_STRING = (r"(?:the|each|every|all(?: the)?) (?:binary )?(?:strings?|words?|inputs?) (?:also )?(?:must |should )?"
                r"(?:starts?|ends?|begins?|contains?|includes?|has|have|is|are|does|do|terminates?|initiates?|consists?)\b")
_NEW_STRINGS = (r"(?:(?:the|a|an|only|just|then|all|every|any|each|other) )*"
                r"(?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?"
                r"(?:strings?|words?|inputs?|sequences?|numbers?(?! of)|integers?|those|ones|others)(?![\w-])")
# "those with 00", "any with 00": a determiner and no noun
_WITHOUT_NOUN = r"(?:(?:all|those|any|every|each) )+(?:not )?with\b"
# "multiples of 2 and multiples of 3" lists two sets of numbers as much as it asks for both
_BASES = r"(?:(?:all|the|only|binary|ternary|octal|decimal|hexadecimal|hex) )*"
_MULTIPLES_NOUN = rf"{_BASES}multiples of\b"
# a first condition that names a set of numbers without "that are"
_NUMBER_SET = rf"{_BASES}(?:(?:even|odd) (?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?numbers?|multiples of|numbers? divisible by)\b"
_ENDS_IN_A_SYMBOL = r"(?:^| )(?:\u00a7\d+\u00a7|[0-9]+|[abc]+|[a-z]|zeroe?|one)(?:'?s)?$"
_NAMES_VALUE = (r"\b(?:values?|integers?|numbers(?! of)|(?:binary|decimal|ternary|octal|hexadecimal|hex) (?:number|multiple)"
                r"|represent\w*|encod\w*|strings?|inputs?|words?)\b")
_QUANTITIES = ("LENGTH", "LENGTH_MOD", "COUNT", "PARITY", "COUNT_MOD", "PRODUCT", "BARE_BOUND", "BARE_COUNT",
               "BARE_PLURAL", "OCCURS", "DIFF", "DIGIT_SUM", "COMPARE", "TIMES")
_COUNTED = ("COUNT", "PARITY", "COUNT_MOD", "CONSECUTIVE", "OCCURS", "MAX_RUN")
# Clauses that say by themselves what they are about.
_COMPLETE = ("STARTS", "ENDS", "CONTAINS", "LENGTH", "LENGTH_MOD", "PRODUCT", "SAME_ENDS", "DIFFERENT_ENDS", "PALINDROME", "EVERYTHING",
             "SYMBOL_AT", "SYMBOL_AT_END",
             "FOLLOWED", "ORDERED", "PRECEDES", "DIFF", "DIGIT_SUM", "VALUE_BOUND", "COMPARE", "TIMES")
_FRAGMENTS = ("BARE_START", "BARE_END", "BARE_SAME", "BARE_DIFFERENT", "BARE_BOUND", "BARE_COUNT", "BARE_PLURAL", "BARE_OBJECT")


def _check_follow_ons(atoms: List[Atom], operator: str) -> None:
    """
    A clause after "and" or "or" is accepted only if what it is about is settled.
    Anything not listed here is refused; _join settles the fragments.
    """
    for i, atom in enumerate(atoms[1:], 1):
        before = [a.kind for a in atoms[:i]]
        if atom.kind in _COMPLETE or atom.kind in _FRAGMENTS:
            continue
        if atom.kind in ("DIVISIBLE", "REMAINDER", "POWER"):
            # after a length or a count, "divisible by 3" may be about that quantity
            if atom.names_value or not any(kind in _QUANTITIES for kind in before):
                continue
            _fail("It is not clear what is divisible. Say \"length is divisible by 3\", "
                  "\"number of 1s is divisible by 3\" or \"the binary value is divisible by 3\".")
        if atom.kind in _COUNTED:
            # "starts with 1 or at least two 0s" may mean "starts with at least two 0s"
            if atom.own_subject or not any(kind in ("STARTS", "ENDS", "BARE_START", "BARE_END") for kind in before):
                continue
            # "ends with 0 but not with two 0s" may only mean "does not end with 00"
            if atom.leading_not and atom.verb == "with":
                _fail("\"not with\" may mean \"does not end with\" or \"does not contain\". Say which, for example "
                      "\"... but does not have two consecutive 0s\".")
            if atom.form == "named" or (atom.verb and (atom.verb != "with" or operator == "AND")):
                continue
            # "and an even number of 0s" is no beginning or ending; "two 0s in a row" can be one
            bounded = atom.kind == "COUNT" and atom.cmp in ("at least", "at most", "more than", "fewer than")
            if (bounded or atom.kind == "PARITY") and not atom.verb and not atom.negated and operator == "AND":
                continue
            _fail("It is not clear whether this belongs to \"starts\" or \"ends\". Add a verb, for example "
                  "\"... or contains two consecutive 0s\" or \"... and has at least two 0s\".")
        _fail(f"These conditions cannot be combined. {_EXAMPLES}")


def _substring_or_run(pattern: str) -> str:
    shown = pattern if len(pattern) <= 12 else pattern[:9] + "..."
    return (f"\"consecutive {shown}\" could mean the substring {shown} or {shown} twice in a row. Say "
            f"\"contains {shown}\" or \"contains two consecutive '{shown}'\".")


def _which_verb(atom: Atom) -> None:
    shown = atom.pattern if len(atom.pattern) <= 12 else atom.pattern[:9] + "..."
    _fail(f"It is not clear which verb applies to \"{shown}\". Write it out, for example "
          f"\"contains {shown}\", \"does not contain {shown}\" or \"starts with {shown}\".")


def _narrows(previous: Atom, pattern: str) -> bool:
    """In "starts with 1 but not 11" the second pattern is a longer beginning."""
    extends = pattern.startswith if previous.kind == "STARTS" else pattern.endswith
    return len(pattern) > len(previous.pattern) and extends(previous.pattern)


def _stands_alone(text: str, negated_text: str, operator: str) -> bool:
    """Is this clause, which follows a negated one, clearly outside the negation?"""
    if re.match(_SAME_STRING, text, re.I):
        return True
    if re.match(r"(?:starts|ends|begins|contains|includes|has|terminates|initiates|is|are|it|they|that|which)\b"
                r"|(?:(?:the|its) )?(?:length|(?:number|count) of \S+) (?:is|mod)\b"
                r"|(?:the )?(?:first|last) (?:symbol|letter|character|digit|bit) is\b", text, re.I):
        return True
    # "with no 11 and of even length": "no" cannot reach past a new preposition.
    return bool(operator == "AND" and re.match(r"(?:of|with) ", text, re.I)
                and re.search(r"\b(?:no|without)\b", negated_text, re.I))


def _join(atoms: List[Atom], operator: str, parser: _Clause) -> List[Atom]:
    """Complete the clauses that borrow words from a neighbour, or refuse."""
    incomplete = f"A condition is incomplete. {_EXAMPLES}"
    patterned = ("STARTS", "ENDS", "CONTAINS")
    out: List[Atom] = []
    i = 0
    while i < len(atoms):
        atom = atoms[i]
        previous = out[-1] if out else None
        i += 1

        if atom.kind in ("BARE_START", "BARE_END"):
            # "start and end with 1", "begin or end with 00 or 11"
            partner = atoms[i] if i < len(atoms) else None
            i += 1
            if atom.kind == "BARE_START" and partner and partner.kind == "BARE_SAME":
                if operator != "AND" or atom.negated or partner.negated:
                    raise NotUnderstood(incomplete)
                out.append(Atom("SAME_ENDS", unit=partner.unit, base=atom.base or partner.base))
                continue
            if atom.kind == "BARE_START" and partner and partner.kind == "BARE_DIFFERENT":
                if operator != "AND" or atom.negated or partner.negated:
                    raise NotUnderstood(incomplete)
                out.append(Atom("DIFFERENT_ENDS", unit=partner.unit, base=atom.base or partner.base))
                continue
            first, second = ("STARTS", "ENDS") if atom.kind == "BARE_START" else ("ENDS", "STARTS")
            if not partner or partner.kind != second or partner.negated or atom.negated:
                raise NotUnderstood(incomplete)
            patterns = [partner.pattern]
            while i < len(atoms) and (atoms[i].kind == "BARE_OBJECT" or atoms[i].weak == "with"):
                if atoms[i].negated:
                    _fail(_AMBIGUOUS_NOT)
                if atoms[i].noun and atoms[i].noun != partner.noun:
                    _which_verb(atoms[i])
                patterns.append(atoms[i].pattern)
                i += 1
            if len(patterns) > 1 and operator != "OR":
                _fail(_TWO_ENDS)
            # every listed pattern belongs to both verbs
            out += [Atom(kind, pattern=p, prep=True, base=atom.base or partner.base)
                    for kind in (first, second) for p in patterns]

        elif atom.kind in ("BARE_SAME", "BARE_DIFFERENT"):
            raise NotUnderstood(incomplete)

        elif atom.kind == "BARE_BOUND":
            # "length at least 2 and at most 4": the second bound completes a range
            # "at least two 1s and at most 4" means 1s only if "and", with nothing else to bound
            counted = previous is not None and previous.kind == "COUNT" and (
                previous.form == "named" or previous.form == "listed" and operator == "AND"
                and not any(a.kind in _QUANTITIES for a in out[:-1]))
            if previous is None or not (previous.kind == "LENGTH" or counted) or not (
                    (previous.high is None and atom.low is None) or (previous.low is None and atom.high is None)):
                raise NotUnderstood(incomplete)
            if previous.negated or atom.negated:
                _fail(_AMBIGUOUS_NOT)
            out.append(Atom(previous.kind, pattern=previous.pattern, low=atom.low, high=atom.high))

        elif atom.kind == "BARE_COUNT":
            # "at least two a's and two b's"
            if previous is None or previous.kind != "COUNT" or previous.form != "listed":
                raise NotUnderstood(incomplete)
            if previous.negated or atom.negated:
                _fail(_AMBIGUOUS_NOT)
            low, high = parser.bounds(previous.cmp, atom.low or 0)  # a BARE_COUNT has a number
            out.append(Atom("COUNT", pattern=atom.pattern, low=low, high=high, cmp=previous.cmp, form="listed"))

        elif atom.kind == "BARE_PLURAL":
            # "even number of 0s and 1s": each of them
            if previous is None or previous.kind != "PARITY" or previous.form != "adjective" or operator != "AND":
                raise NotUnderstood(incomplete)
            if previous.negated or atom.negated:
                _fail(_AMBIGUOUS_NOT)
            out.append(Atom("PARITY", pattern=atom.pattern, low=previous.low, form="adjective"))

        elif atom.kind == "BARE_OBJECT":
            # "contains 'ab' or 'ba'", "contains 00 but not 11"
            if previous is None or previous.kind not in patterned:
                # "substring 00" says what it means without a verb
                if atom.noun in ("substring", "sub-string"):
                    out.append(Atom("CONTAINS", negated=atom.negated, pattern=atom.pattern))
                    continue
                raise NotUnderstood(incomplete)
            if previous.negated:
                _fail(_AMBIGUOUS_NOT)
            if previous.kind != "CONTAINS":
                # "... but not the substring 00" is not "does not start with 00"
                if atom.noun and (atom.noun != previous.noun or atom.negated or atom.noun.startswith("sub")):
                    _which_verb(atom)
                # "never 11" also reads as "at no point", which is not what "not 11" narrows
                if atom.negated and (atom.never or operator != "AND" or atom.article or len(out) != 1
                                     or not _narrows(previous, atom.pattern)):
                    _which_verb(atom)
                if operator == "AND" and not atom.negated:
                    _fail(_TWO_ENDS)
            out.append(Atom(previous.kind, negated=atom.negated, pattern=atom.pattern, prep=previous.prep,
                            noun=previous.noun))

        elif atom.weak and previous and any(a.kind not in ("CONTAINS", "CONSECUTIVE") for a in out):
            # "ends with 00 or with 11" repeats "ends"; it does not mean "contains"
            if atom.weak == "with" and previous.kind in ("STARTS", "ENDS") and previous.prep:
                if previous.negated or atom.negated:
                    _fail(_AMBIGUOUS_NOT)
                if operator == "AND":
                    _fail(_TWO_ENDS)
                out.append(Atom(previous.kind, pattern=atom.pattern, prep=True))
            elif atom.weak == "has" and operator == "AND":
                out.append(atom)
            else:
                _fail("It is not clear which verb applies. Write each condition out, "
                      "for example \"ends with 00 or contains 11\".")

        else:
            out.append(atom)
    return out


def _conventional_alphabet(used: List[str]) -> List[str]:
    """
    The alphabet of a request that does not name one. Only the textbook cases are
    assumed: binary, {a,b}, {a,b,c} and binary with {a,b}. Anything else is asked for.
    """
    symbols = set(used)
    unusual = [c for c in used if c not in "01abc"]
    if "c" in symbols and not {"a", "b"} <= symbols:
        unusual.append("c")
    if unusual:
        _fail(f"Name the alphabet, because the other symbols used with '{unusual[0]}' are not stated: "
              f"start with \"over {{...}},\" and list every symbol.")
    letters = {"a", "b"} | symbols - {"0", "1"} if symbols - {"0", "1"} else set()
    digits = {"0", "1"} if symbols & {"0", "1"} or not letters else set()
    if len(symbols) == 1 and letters:
        return [used[0], "a" if used[0] == "b" else "b"]
    return sorted(digits | letters)


_TAIL_START = r"^,? (?:with|and|where|such that|having|of|whose) "
_ENDLESS_PALINDROMES = ("Palindromes of any length are not a regular language, so no DFA exists for them. "
                        "With a length limit one does: try \"palindromes of length 3\".")


def _limit_palindromes(operator: str, atoms: List[Atom]) -> None:
    """A palindrome condition can be built only beside an upper limit on the length."""
    palindromes = [a for a in atoms if a.kind == "PALINDROME"]
    limits = [a.high for a in atoms if a.kind == "LENGTH" and a.high is not None and not a.negated]
    if palindromes and limits and operator == "AND":
        for atom in palindromes:
            atom.high = min(limits)


def _shaped(text: str, quoted: List[str], declared: List[List[str]]) -> Optional[LogicSpec]:
    """The spec of a request written as blocks in order, or None if it is not one."""
    lead = _prefix_of(_LEAD_IN, text)
    shape = blocks.read(text[lead.end():].strip(" ,:"), quoted)
    if shape is None:
        return None
    if shape.binary:
        declared = declared + [list(NAMED_ALPHABETS["binary"])]
    alternatives = shape.alternatives
    used = list(dict.fromkeys(c for each in alternatives for block in each for c in block.word))
    if declared:
        if any(set(d) != set(declared[0]) for d in declared):
            _fail("The request names two different alphabets.")
        alphabet = declared[0]
        missing = [c for c in used if c not in alphabet]
        if missing:
            _fail(f"'{missing[0]}' is not in the alphabet {{{', '.join(alphabet)}}}.")
    elif not used:
        _fail("Name the alphabet, for example \"over {1,2,3}\".")
    else:
        alphabet = _conventional_alphabet(used) if set(used) <= set("01abc") else used
    if not alternatives:  # in non-decreasing order: a block for each symbol in turn
        alternatives = [[blocks.Block(c, 0, None) for c in sorted(alphabet)]]

    def node(logic_type, target=None, children=None):
        return LogicSpec(logic_type=logic_type, target=target, alphabet=list(alphabet), children=children or [])

    shapes = [node("BLOCKS", blocks.encode(each)) for each in alternatives]
    spec = shapes[0] if len(shapes) == 1 else node("OR", children=shapes)
    if shape.tail:
        if len(shapes) > 1:
            _fail("It is not clear which alternative the last condition belongs to.")
        rest = re.sub(_TAIL_START, "", shape.tail)
        operator, atoms = _conditions(_body(f"strings with {_sub(r'^(?:the )?total ', '', rest)}"), quoted)
        if operator != "AND" and len(atoms) > 1:
            _fail("Join the conditions after the blocks with \"and\".")
        _alphabet(atoms, [list(alphabet)])
        spec = node("AND", children=shapes + [_spec(atom, alphabet) for atom in atoms])
    check_spec(spec)
    _check_satisfiable(spec)
    return spec


def _check_satisfiable(spec: LogicSpec) -> None:
    """
    Refuse an "and" that no string satisfies: in English it was meant as something
    else. A search that runs out of room proves nothing and lets the spec through.
    """
    if not _has_a_string(spec):
        _fail(_NO_STRING)


def _has_a_string(spec: LogicSpec) -> bool:
    """False only when the whole machine was walked and nothing is accepted."""
    start, step, accepts = DeterministicValidator()._reference(spec, spec.alphabet)
    seen, queue = {start}, [start]
    for state in queue:
        if accepts(state):
            return True
        for symbol in spec.alphabet:
            following = step(state, symbol)
            if following not in seen:
                seen.add(following)
                queue.append(following)
        # twice what the builder accepts: anything bigger is refused there
        if len(seen) * len(spec.alphabet) > 2 * MAX_PRODUCT_CELLS:
            return True
    return False


def _alphabet(atoms: List[Atom], declared: List[List[str]]) -> List[str]:
    named = {c for a in atoms for c in a.pattern + a.then}
    lettered = bool(named) and named <= {"a", "b"} and not any(a.of_numbers for a in atoms)
    for atom in atoms:
        if atom.base and atom.base.lower() == "binary" and lettered:
            declared.append(["a", "b"])
        elif atom.base:
            declared.append(list(NAMED_ALPHABETS[atom.base.lower()]))
    used = list(dict.fromkeys(c for a in atoms for c in a.pattern + a.then))

    if not declared:
        if any(a.decimal_value for a in atoms):
            _fail("\"Decimal\" describes the number here, not the digits of the strings. Say which base "
                  "they use, for example \"binary strings divisible by 4\".")
        if any(a.kind == "EVERYTHING" for a in atoms):
            raise NotUnderstood("Name the alphabet, for example \"all strings over {a,b}\".")
        if any(a.kind in ("SAME_ENDS", "DIFFERENT_ENDS") and a.unit in ("letter", "digit") for a in atoms):
            _fail("Name the alphabet, for example \"over {a,b}\".")

    if declared:
        if any(set(d) != set(declared[0]) for d in declared):
            _fail("The request names two different alphabets.")
        alphabet = declared[0]
        missing = [c for c in used if c not in alphabet]
        if missing:
            _fail(f"'{missing[0]}' is not in the alphabet {{{', '.join(alphabet)}}}.")
    else:
        alphabet = _conventional_alphabet(used)

    for unit in (a.unit for a in atoms):
        # "at least 2 letters" is not the length once digits are possible too
        covers = {"letter": all(c.isalpha() for c in alphabet),
                  "digit": all(c.isdigit() for c in alphabet) or set(alphabet) == set(NAMED_ALPHABETS["hex"]),
                  "bit": set(alphabet) <= {"0", "1"}}
        if not covers.get(unit or "", True):
            _fail(f"Not every symbol of {{{', '.join(alphabet[:10])}}} is a {unit}. Say \"symbols\" for the length, "
                  f"or name the symbols to count.")

    if len(alphabet) > MAX_ALPHABET:
        _fail(f"Alphabets with more than {MAX_ALPHABET} symbols are not supported.")

    kinds = {a.kind for a in atoms}
    # A base is never inferred from the symbols in a pattern: it has to be named.
    bases = [set(digits) for digits in NAMED_ALPHABETS.values()] if declared else [{"0", "1"}]
    if "POWER" in kinds and set(alphabet) != {"0", "1"}:
        _fail("Powers of 2 are only supported for binary strings.")
    # a sum of digits needs digits, not a base: "over 1,2,3" will do once the alphabet is stated
    summable = bool(declared) and all(c.isdigit() for c in alphabet)
    needs_base = {"DIVISIBLE", "REMAINDER", "VALUE_BOUND"} if summable else {
        "DIVISIBLE", "REMAINDER", "VALUE_BOUND", "DIGIT_SUM"}
    if kinds & needs_base and set(alphabet) not in bases:
        _fail("Divisibility needs a number base. Use binary, ternary, octal, decimal or hexadecimal digits.")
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
    if kind == "EVERYTHING":
        return negate(node("MIN_LENGTH", "0"))
    if kind == "PALINDROME":
        # over one symbol every string reads the same both ways
        if len(alphabet) == 1:
            return negate(node("MIN_LENGTH", "0"))
        if high is None:
            _fail(_ENDLESS_PALINDROMES)
        check_spec(node("SHORT_PALINDROME", str(high)))
        return negate(node("SHORT_PALINDROME", str(high)))
    if kind in ("SAME_ENDS", "DIFFERENT_ENDS", "BALANCED"):
        if len(alphabet) > 2:
            same = node("SAME_ENDS")
        else:
            pairs = [node("AND", children=[node("STARTS_WITH", c), node("ENDS_WITH", c)]) for c in alphabet]
            same = pairs[0] if len(pairs) == 1 else node("OR", children=pairs)
        if kind == "SAME_ENDS":
            return negate(same)
        if kind == "BALANCED":
            # as many 01 as 10: the string ends on the symbol it began with, or is empty
            return node("OR", children=[node("EXACT_LENGTH", "0"), same])
        # different first and last symbols: not the same, and not the empty string
        return negate(node("AND", children=[node("NOT", children=[same]), node("MIN_LENGTH", "1")]))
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
    if kind in ("FOLLOWED", "ORDERED", "PRECEDES"):
        if ":" in pattern + atom.then:
            _fail("A colon cannot be used as a symbol here.")
        if kind == "FOLLOWED":
            return node("FOLLOWED_BY", f"{pattern}:{atom.then}")
        # "all 0s come before all 1s": no 1 before any 0. "no 0 comes before a 1" says it directly.
        first, second = (atom.then, pattern) if kind == "ORDERED" else (pattern, atom.then)
        return node("NOT_BEFORE", f"{first}:{second}")
    if kind == "MAX_RUN":
        return node("NOT_CONTAINS", pattern * (int(low or 0) + 1))
    if kind == "DIFF":
        return negate(node("COUNT_DIFF_MOD", f"{pattern}:{atom.then}:{high}"))
    if kind == "DIGIT_SUM":
        return negate(node("SUM_MOD", f"{low}:{high}"))
    if kind == "COMPARE":
        comparison = counts.decode(atom.detail)
        if atom.negated:
            comparison = comparison._replace(op=counts.OPPOSITE[comparison.op])
        return node("COUNT_COMPARE", counts.encode(comparison))
    if kind == "TIMES":
        # a product is odd only if both counts are, and even as soon as one is
        odd = bool(low) != atom.negated
        each = [node("ODD_COUNT" if odd else "EVEN_COUNT", symbol) for symbol in (pattern, atom.then)]
        return node("AND" if odd else "OR", children=each)
    if kind == "VALUE_BOUND":
        limits = [node(f"VALUE_{end}", str(value)) for end, value in (("MIN", low), ("MAX", high)) if value is not None]
        return negate(limits[0] if len(limits) == 1 else node("AND", children=limits))
    if kind == "POWER":
        # a power of 2 is written with exactly one 1
        return negate(node("AND", children=[node("MIN_COUNT", "1:1"), node("MAX_COUNT", "1:1")]))
    if kind == "REMAINDER":
        return negate(node("VALUE_MOD", f"{low}:{high}"))
    if kind in ("SYMBOL_AT", "SYMBOL_AT_END"):
        return negate(node(kind, f"{low}:{pattern}"))
    if kind == "OCCURS":
        limits = [node(f"{end}_OCCURRENCES", f"{pattern}:{value}")
                  for end, value in (("MIN", low), ("MAX", high)) if value is not None]
        return negate(limits[0] if len(limits) == 1 else node("AND", children=limits))
    if kind == "PRODUCT":
        odd = bool(low) != atom.negated
        return node("PRODUCT_ODD" if odd else "PRODUCT_EVEN")
    if kind == "PARITY":
        odd = bool(low) != atom.negated
        return node("ODD_COUNT" if odd else "EVEN_COUNT", pattern)
    if kind == "LENGTH_MOD":
        if atom.negated and high == 2:
            return node("LENGTH_MOD", f"{int(not low)}:2")  # the other parity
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


_BASE_VERB = {form: verb for verb, forms in (
    ("start", "starts starting"), ("begin", "begins beginning"), ("end", "ends ending"),
    ("contain", "contains containing"), ("include", "includes including"), ("have", "has having"),
) for form in [verb, *forms.split()]}


def _neither(body: str) -> str:
    """
    "strings that neither start with 0 nor end with 1" is "do not ... and do not ...".
    Only with a verb on both sides and nothing else in the request.
    """
    found = re.fullmatch(
        r"(?P<head>(?:(?:all|the) )*(?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?(?:(?:strings?|words?) )?)"
        r"(?:(?:that|which) )?neither (?P<first>.+?) nor (?P<second>.+)", body, re.I)
    if not found:
        return body
    clauses = []
    for part in (found["first"], found["second"]):
        verb, _, rest = part.partition(" ")
        base = _BASE_VERB.get(verb.lower())
        if not base or not rest or re.search(r"\b(?:and|or|nor|not|no|neither)\b", rest, re.I):
            return body
        clauses.append(f"do not {base} {rest}")
    head = found["head"]
    return f"{head}that {clauses[0]} and {clauses[1]}" if head else f"{clauses[0]} and {clauses[1]}"


# "non-empty strings with ..." and "strings of odd length that ..." state two conditions
# on the same strings. Only at the very start: after a "not" the meaning differs.
_MORE = r"(?=(?:that|which|with|containing|starting|ending|beginning|having|of)\b)"
_BOTH_CONDITIONS = (
    (rf"^((?:(?:all|the|only) )*)non-?empty ((?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?(?:strings?|words?)) {_MORE}",
     r"\1\2 of length at least 1 and "),
    (rf"^((?:(?:all|the|only) )*(?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?(?:strings?|words?) of "
     rf"(?:even|odd) length),? {_MORE}", r"\1 and "),
)


_NEGATION = r"\b(?:not|no|never|neither|nor|without|except)\b"


def _spread_divisors(body: str) -> str:
    """"divisible by 2 or 3" says "divisible by" twice."""
    found = re.fullmatch(rf"(?P<head>.*?)(?P<verb>{_MULTIPLE}) (?P<a>\d+) (?P<op>or|and) (?P<b>\d+)", body, re.I)
    # "11" or "01" beside a divisor may be a pattern of symbols rather than a second number
    if (not found or re.fullmatch(r"0\d*|[01]{2,}", found["b"])
            or re.search(rf"{_NEGATION}|\b(?:and|or)\b|,", found["head"], re.I)):
        return body
    again = found["head"][_prefix_of(_SUBJECT, found["head"]).end():]
    return f"{found['head']}{found['verb']} {found['a']} {found['op']} {again}{found['verb']} {found['b']}"


def _separate_conditions(body: str) -> str:
    """
    Put "and" where a sentence states two conditions side by side. Each pattern is
    tied to the start of the sentence, so no "not" can be standing in front.
    """
    numbers = rf"(?:(?:all|the) )?(?:{_A_BASE} )?numbers (?:(?:that|which) (?:are )?)?{_MULTIPLE} \d+"
    parity = rf"(?:(?:all|the) )?(?:{_A_BASE} )?(?:even|odd) (?:{_A_BASE} )?numbers"
    body = _sub(rf"^({numbers}|{parity}) (?=(?:that|which|with|without|of) )", r"\1 and ", body)
    length = (rf"(?:(?:all|the) )?(?:{_A_BASE} )?(?:strings?|words?) (?:of|with|having) (?:a )?length "
              rf"(?:(?:at least|at most|exactly|more than|fewer than) )?\d+")
    body = _sub(rf"^({length}) (?=(?:whose|that|which|where) )", r"\1 and ", body)
    # "starts with 0 but not with 00": the second is a longer beginning, so it is left out
    found = re.fullmatch(rf"(?P<head>(?:(?:all )?(?:{_A_BASE} )?strings? (?:that|which) )?)"
                         r"(?P<verb>starts?|begins?|ends?) with (?P<a>[0-9a-z]+) and not with (?P<b>[0-9a-z]+)",
                         body, re.I)
    if found:
        verb, a, b = found["verb"].lower(), found["a"], found["b"]
        longer = b.endswith(a) if verb.startswith("end") else b.startswith(a)
        if longer and len(b) > len(a):
            body = f"{found['head']}{verb} with {a} and does not {_BASE_VERB[verb]} with {b}"
    return body


# "at least two 0s or two 1s next to each other": do the last words belong to both counts?
_SYMS = r"(?:zeroe?s|ones|[0-9a-z]'?s|\u00a7\d+\u00a7'?s?)"
# Whatever stands between the two ("or also", ">=", "no more than"), it is the same question.
_ADJACENCY_WORDS = (r"(?:next to each other|adjacent to each other|side by side|in a row|consecutively|together"
                    r"|back to back)")
# the first of two counts, unless it has such words of its own
_A_COUNT = (rf"\b{_NUM} (?:or (?:more|fewer|less) )?"
            rf"(?:(?:occurrences|copies) of (?:zero|one|[0-9a-z]|\u00a7\d+\u00a7)|{_SYMS})(?![\w])"
            rf"(?! {_ADJACENCY_WORDS}\b)")
_SHARED_ADJACENCY = (
    rf"{_A_COUNT}.*?\b(?:and|or)\b.*?(?<![\w])(?:{_NUM} )?{_SYMS} (?P<words>{_ADJACENCY_WORDS})\b")

# The only openings under which the first half of "A and B, or C and D" says nothing about the
# second: a verb, or a bare subject and then a verb. "strings of odd length that ..." does.
_BARE_GROUP = (
    r"(?:(?:(?:all|the) )?(?:binary )?(?:strings?|words?|numbers?) (?:(?:that|which) )?)?"
    r"(?:starts?|starting|begins?|beginning|ends?|ending|contains?|containing|has|have|having)\b")


_SHARED_LENGTH = (r"((?:(?:all|the) )?(?:binary )?(?:strings?|words?) of length (?:(?:at least|at most|exactly) )?\d+) "
                  r"(?:that|which) (?=(?:starts?|begins?|ends?|contains?|has|have)\b)")


def _two_groups(body: str) -> Optional[Tuple[str, str]]:
    """
    "A and B, or C and D": the comma says how the conditions group. Only that shape,
    with a verb after the "or", no "not" before it that could reach across, and
    nothing at either end that could be meant for both halves.
    """
    parts = body.split(", or ")
    if len(parts) != 2:
        return None
    first, second = re.sub(r"^either ", "", parts[0], flags=re.I), parts[1]
    for part in (first, second):
        if "," in part or not re.search(r" and ", part, re.I) or re.search(r"\bor\b", part, re.I):
            return None
    if re.search(_NEGATION, first, re.I) or not re.match(r"(?:starts?|begins?|ends?|contains?|has|have)\b", second, re.I):
        return None
    lead = _prefix_of(_LEAD_IN, first)
    conditions = first[lead.end():].strip()
    opening = re.match(_BARE_GROUP, conditions, re.I)
    if lead["only_first"] or lead["only"] or not opening:
        return None
    # "strings having length 3 that start with ...": what stands before "that" is the subject
    if any(re.search(r"\b(?:that|which|whose|where)\b", part, re.I)
           for part in (conditions[opening.end():], second)):
        return None
    if re.search(r"\b(?:except|excluding|other than|unless|but)\b", body, re.I):
        return None
    return first, second


def _conditions(body: str, quoted: List[str]) -> Tuple[str, List[Atom]]:
    """The conditions of a request, and the word that joins them."""
    try:
        operator, atoms = _clauses(body, quoted)
    except PromptError as error:
        raise type(error)(str(error).replace("~", "")) from None
    for i, atom in enumerate(atoms):
        if atom.exception and (atom.negated or i != len(atoms) - 1 or (i and operator != "AND")):
            _fail("It is not clear where the exception ends. Put \"except the empty string\" last, after "
                  "conditions joined by \"and\".")
        if atom.kind in ("FOLLOWED", "ORDERED", "MAX_RUN") and atom.negated:
            _fail("A \"not\" here can be read two ways. Say what the strings must or must not contain.")
    return operator, atoms


def _balanced(body: str) -> Optional[Atom]:
    """"an equal number of 01 and 10": the one comparison of counts a DFA can do."""
    found = re.fullmatch(
        r"(?:(?:all |the )?(?P<base>binary )?(?:strings?|words?) )?(?:(?:that|which) )?"
        r"(?:(?:have|has|having|with|containing|contain) )?(?:(?:an|the) )?(?:equal|same) (?:number|count)s? of "
        r"(?:occurrences of )?(?:(?:the )?substrings? )?(?P<x>01|10|ab|ba) and (?P<y>01|10|ab|ba)"
        r"(?: (?:as )?substrings)?", body, re.I)
    if not found or found["x"] != found["y"][::-1]:
        return None
    return Atom("BALANCED", pattern=found["x"], base="binary" if found["base"] else None)


def _say_in_full(body: str) -> str:
    """Write out the words a sentence leaves out, where only one reading is possible."""
    # "length is divisible by 3 but not by 5", "... or by 7"
    body = _sub(r"\b(length (?:is )?divisible by \d+) (or|and)( not)? by (\d+)$", r"\1 \2 length is\3 divisible by \4", body)
    # "length leaves remainder 1 when divided by 3 or by 5"
    body = _sub(r"\b(length mod~ \d+ is (\d+)) (or|and) by (\d+)$", r"\1 \3 length mod~ \4 is \2", body)
    body = _sub(r"\b(length (?:is )?(?:divisible by \d+|mod~ \d+ is \d+)) (or|and) (?=mod~ \d+ is \d+$)",
                r"\1 \2 length ", body)
    # "strings of length at least 4 with second symbol is b and ..."
    body = _sub(rf"^((?:(?:all|the) )*(?:{_A_BASE} )?(?:strings?|words?) of length "
                rf"(?:(?:at least|at most|exactly) )?\d+) "
                rf"(?=with (?:{'|'.join(_PLACES)}) )", r"\1 and ", body)
    # "with an odd number of a that start with b"
    return _sub(r"^((?:(?:all|the) )?(?:(?:binary )?(?:strings?|words?) )?with (?:an? )?(?:even|odd) number of "
                r"(?:\u00a7\d+\u00a7|[0-9a-z])(?:'?s)?) (?:that|which) (?=(?:starts?|ends?|begins?|contains?)\b)",
                r"\1 and ", body)


def _not_either(body: str) -> str:
    """
    "do not contain 00 or 11" is read as neither one. Only where the sentence ends in
    the list of patterns and nothing earlier could be the start of another reading.
    """
    pattern = r"(?:\u00a7\d+\u00a7|[0-9]+|[abc]+)"
    found = re.fullmatch(
        rf"(?P<head>.*?)(?P<verb>\b(?:do|does) not (?:contain|include)|\bnot (?:containing|including)) "
        rf"(?:either )?(?P<list>{pattern}(?: or {pattern})+)", body, re.I)
    if not found or re.search(rf"{_NEGATION}|\bor\b", found["head"], re.I):
        return body
    listed = re.split(r" or ", found["list"], flags=re.I)
    return found["head"] + " and ".join(f"{found['verb']} {each}" for each in listed)


def _body(text: str) -> str:
    """The conditions of a request, in the forms the rules read."""
    body = _unify_phrasing(text)
    lead = _prefix_of(_LEAD_IN, body)
    body = body[lead.end():].strip(" ,:")
    if not body:
        raise NotUnderstood(f"The request does not state a condition. {_EXAMPLES}")
    if re.match(r"only\b", body, re.I):
        _fail(_AMBIGUOUS_ONLY)
    if lead["only_first"] or lead["only"]:
        _check_only(body)

    # not beside an "or": there is no settled way to group the two
    if not re.search(r"\bor\b", body, re.I):
        for pattern, rewritten in _BOTH_CONDITIONS:
            body = _sub(pattern, rewritten, body)

    # "binary numbers divisible by 3 that end with 1" states two conditions. Only when the
    # numbers are the whole subject: after a "not" the split would free the second one from it.
    body = _sub(rf"^((?:(?:all|the) )?(?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?numbers "
                rf"(?:(?:that|which) (?:are )?)?{_MULTIPLE} \d+) (?=(?:that|which|with|of) )", r"\1 and ", body)
    # "... of even length except the empty string": the exception is one more condition
    body = _sub(r"\b(?:except|other than) (?:for )?(?:the )?empty (?:string|word)$", "except the empty string", body)
    cut = re.search(r" except the empty string$", body, re.I)
    if cut:
        before = body[:cut.start()]
        only_subject = re.fullmatch(r"(?:(?:all|the) )?(?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?"
                                    r"(?:strings?|words?|numbers?|integers?|inputs?|sequences?)", before, re.I)
        if not only_subject and not re.search(r"(?:^| )(?:and|or)$", before, re.I):
            body = before + " and" + body[cut.start():]
    # "palindromes of length 3" is "strings that are palindromes and have length 3"
    body = _sub(r"^((?:(?:all|the) )?(?:binary )?)palindromes\b", r"\1strings that are palindromes", body)
    body = _sub(r"\bpalindromes (?:of|with|having) (?=(?:a )?length\b)", "palindromes and have ", body)
    return _not_either(_neither(_spread_divisors(_separate_conditions(_say_in_full(body)))))


_STRINGS = (r"(?:(?:all|the) )?(?:(?P<base>binary) )?(?:(?:strings?|words?) )?"
            r"(?:(?:where|in which|in that|such that) )?")
_ALTERNATE = rf"{_STRINGS}(?:the )?(?P<x>{_ONE})(?:'?s)? and (?:the )?(?P<y>{_ONE})(?:'?s)? alternate"
_ALTERNATING = (rf"(?:(?:an?|the) )?(?:(?P<base>binary) )?(?:alternate|alternating) sequences? of "
                rf"(?:the )?(?P<x>{_ONE})(?:'?s)? and (?:the )?(?P<y>{_ONE})(?:'?s)?")
_NEIGHBOURS = (rf"{_STRINGS}(?:every|each) (?P<x>{_ONE}) has (?:an? )?(?P<y>{_ONE}) (?:just|immediately|directly) "
               rf"(?:(?P<side>before|after|before and after) it)"
               rf"(?: and (?:an? )?(?P<z>{_ONE}) (?:just|immediately|directly) after it)?")
_LENGTH_SUM = (r"(?:(?:all|the) )?(?:strings?|words?) (?:whose length is|of length) (?:of the form )?"
               r"(?P<p>\d+) ?\*? ?(?P<i>[ijkmn]) ?\+ ?(?P<q>\d+) ?\*? ?(?P<j>[ijkmn])"
               r"(?:,? (?:where|for) (?:any )?(?:non-?negative )?(?:values (?:of )?)?[ijkmn](?: ?, ?| and )[ijkmn]"
               r"(?: (?:are |is )?(?:at least 0|non-?negative))?)?")


_PIECE = r"(?:\u00a7\d+\u00a7|[0-9]+|[abc]+)"
_AROUND = r"(?:(?:symbols?|characters?|letters?|digits?|bits?) )?"
_WINDOW = (rf"{_STRINGS}(?:(?:that|which) )?(?:contain|containing|with|have|having) (?:(?:a|an|the) )?(?:substring )?"
           rf"(?P<pat>{_PIECE}) (?:(?:that|which) has |with )?at least (?P<before>{_NUM}) {_AROUND}before (?:it )?"
           rf"and at most (?P<after>{_NUM}) {_AROUND}after(?: it)?")
_UNITS = r"(?:symbols|letters|characters|digits|bits)"
_SAME_AFFIX = (rf"{_STRINGS}(?:of length (?:(?P<cmp>at least|at most|exactly) )?(?P<n>\d+) (?:and )?)?"
               rf"(?:(?:whose|where|in which|such that) )?(?:the )?first (?P<k>{_NUM}) {_UNITS} "
               rf"(?:(?:are )?(?:the same as|equal to|equal|identical to|match(?:es)?)|is|are) "
               rf"the last(?: (?P<again>{_NUM}))?(?: {_UNITS})?")
_SAME_BLOCK = (rf"{_STRINGS}(?:(?:that|which) )?(?:begins?|starts?) and ends? with the same "
               rf"(?:block|substring|string) of (?P<k>{_NUM})(?: or (?P<other>{_NUM}))? "
               rf"(?:symbols?|letters?|characters?|digits?|bits?)")
_NOTHING = rf"{_STRINGS}(?:no (?:strings?|words?)(?: (?:are|is) accepted)?|(?:the )?empty (?:language|set))"
# the length named twice, the second time ruling out what the first forces: the exam's empty language
_NEVER = (rf"{_STRINGS}(?:whose )?length (?:is )?divisible by (?P<a>\d+) and (?:the |whose )?length "
          rf"(?:is )?not divisible by (?P<b>\d+)")
_ALL_BUT = (rf"(?:all|every|any) (?:(?P<base>binary) )?(?:strings?|words?) (?:except|other than|apart from) "
            rf"(?:for )?(?P<named>the (?:strings?|words?) )?(?P<list>{_PIECE}(?:(?: and | or |, ?){_PIECE})*)")


def _whole_sentence(body: str, quoted: List[str], declared: List[List[str]]) -> Optional[LogicSpec]:
    """The spec of a sentence that has to be read in one piece, or None."""
    reader = _Clause(quoted)

    def node(alphabet, logic_type, target=None, children=None):
        return LogicSpec(logic_type=logic_type, target=target, alphabet=list(alphabet), children=children or [])

    found = re.fullmatch(_ALTERNATE, body, re.I) or re.fullmatch(_ALTERNATING, body, re.I)
    if found:
        x, y = reader.symbol(found["x"]), reader.symbol(found["y"])
        alphabet = _alphabet([Atom("CONTAINS", pattern=x + y, base=found["base"])], declared)
        if x == y or set(alphabet) != {x, y}:
            _fail("\"Alternate\" is read for two symbols that make up the whole alphabet.")
        return node(alphabet, "AND", children=[node(alphabet, "NOT_CONTAINS", c * 2) for c in (x, y)])

    found = re.fullmatch(textbook.FIRST_ALIKE_LAST_UNLIKE, body, re.I)
    if found:
        k = reader.number(found["k"])
        if not 2 <= k <= MAX_PATTERN_LENGTH:
            _fail("Compare at least the first two symbols with the last one.")
        alphabet = _alphabet([Atom("LENGTH", base=found["base"])], declared)
        # the first k are alike, so "unlike them" means unlike the first symbol
        alike = node(alphabet, "OR", children=[node(alphabet, "STARTS_WITH", c * k) for c in alphabet])
        unlike = node(alphabet, "AND", children=[alike, _spec(Atom("SAME_ENDS", negated=True), alphabet)])
        least = int(found["least"] or 0)
        if least <= k + 1:  # the two parts already force that many symbols
            return unlike
        return node(alphabet, "AND", children=[node(alphabet, "MIN_LENGTH", str(least)), unlike])

    found = re.fullmatch(_NEIGHBOURS, body, re.I)
    if found:
        x, y = reader.symbol(found["x"]), reader.symbol(found["y"])
        side = found["side"].lower()
        z = reader.symbol(found["z"]) if found["z"] else y
        if found["z"] and side != "before":
            return None
        if x in (y, z):
            _fail("Name two different symbols.")
        alphabet = _alphabet([Atom("CONTAINS", pattern=x + y + z, base=found["base"])], declared)
        rules = []
        if side.startswith("before"):
            rules += [("NOT_STARTS_WITH", x)] + [("NOT_CONTAINS", s + x) for s in alphabet if s != y]
        if "after" in side or found["z"]:
            rules += [("NOT_ENDS_WITH", x)] + [("NOT_CONTAINS", x + s) for s in alphabet if s != z]
        return node(alphabet, "AND", children=[node(alphabet, *rule) for rule in dict.fromkeys(rules)])

    found = re.fullmatch(_LENGTH_SUM, body, re.I)
    if found:
        if not declared or len(declared[0]) != 1 or found["i"] == found["j"]:
            _fail("A length such as 2i+5k is read for strings of one symbol, for example "
                  "\"strings of a whose length is 2i+5k\".")
        alphabet = _alphabet([Atom("LENGTH")], declared)
        steps = [reader.number(found["p"]), reader.number(found["q"])]
        if not all(1 <= step <= MAX_PATTERN_LENGTH for step in steps):
            _fail(f"Each step in the length must be between 1 and {MAX_PATTERN_LENGTH}.")
        return node(alphabet, "BLOCKS", blocks.encode([blocks.Block(alphabet[0] * step, 0, None) for step in steps]))

    found = re.fullmatch(_WINDOW, body, re.I)
    if found:
        pattern = reader.text_of(found["pat"])
        alphabet = _alphabet([Atom("CONTAINS", pattern=pattern, base=found["base"])], declared)
        return node(alphabet, "OCCURS_WITHIN",
                    f"{pattern}:{reader.number(found['before'])}:{reader.number(found['after'])}")

    found = re.fullmatch(_SAME_AFFIX, body, re.I)
    if found:
        k = reader.number(found["k"])
        if k == 0 or (found["again"] and reader.number(found["again"]) != k):
            _fail("Compare the same number of symbols at both ends, for example "
                  "\"the first two symbols equal the last two\".")
        alphabet = _alphabet([Atom("LENGTH", base=found["base"])], declared)
        same = node(alphabet, "SAME_AFFIXES", f"{k}:{k}")
        if not found["n"]:
            return same
        low, high = reader.bounds(found["cmp"], reader.number(found["n"]))
        return node(alphabet, "AND", children=[same, _spec(Atom("LENGTH", low=low, high=high), alphabet)])

    found = re.fullmatch(_SAME_BLOCK, body, re.I)
    if found:
        sizes = [reader.number(n) for n in (found["k"], found["other"]) if n]
        if not all(1 <= k <= MAX_PATTERN_LENGTH for k in sizes):
            _fail("A block has at least one symbol.")
        alphabet = _alphabet([Atom("LENGTH", base=found["base"])], declared)
        # two blocks, one at each end, that share no symbol
        each = [node(alphabet, "SAME_AFFIXES", f"{k}:{2 * k}") for k in sizes]
        return each[0] if len(each) == 1 else node(alphabet, "OR", children=each)

    found = re.fullmatch(_NOTHING, body, re.I)
    if found:
        if not declared and not found["base"]:
            _fail("Name the alphabet, for example \"no strings over {a,b} are accepted\".")
        alphabet = _alphabet([Atom("LENGTH", base=found["base"])], declared)
        return node(alphabet, "NOT", children=[node(alphabet, "MIN_LENGTH", "0")])

    found = re.fullmatch(_NEVER, body, re.I)
    if found:
        a, b = reader.number(found["a"]), reader.number(found["b"])
        if not (a and b and a % b == 0):
            return None
        alphabet = _alphabet([Atom("LENGTH", base=found["base"])], declared)
        return node(alphabet, "AND", children=[
            node(alphabet, "LENGTH_MOD", f"0:{a}"),
            node(alphabet, "NOT", children=[node(alphabet, "LENGTH_MOD", f"0:{b}")])])

    found = re.fullmatch(_ALL_BUT, body, re.I)
    listed = [reader.text_of(p) for p in re.split(r" and | or |, ?", found["list"])] if found else []
    # "except 11" alone could also mean "except those containing 11"
    if found and (found["named"] or len(listed) > 1):
        alphabet = _alphabet([Atom("CONTAINS", pattern="".join(listed), base=found["base"])], declared)
        others = [node(alphabet, "NOT", children=[
            node(alphabet, "BLOCKS", blocks.encode([blocks.Block(word, 1, 1)]))]) for word in listed]
        return others[0] if len(others) == 1 else node(alphabet, "AND", children=others)
    return None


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
    text, declared = _take_alphabets(textbook.before_alphabets(text), quoted)
    text = textbook.plain(text, bool(declared))
    shaped = _shaped(text, quoted, declared)
    if shaped is not None:
        return shaped
    shared = re.search(_SHARED_ADJACENCY, text, re.I)
    if shared:
        _fail(f"It is not clear whether \"{shared['words'].lower()}\" belongs to both counts. Say what must appear "
              "together in each condition, for example \"contains 00 or contains 11\".")
    if re.search(r"\b(?:every|each) (?:run|block)s?\b", text, re.I):
        _fail("\"Every run\" does not say what the strings must do. To require one, write "
              "\"contains a run of at least 3 0s\".")
    length = re.match(_SHARED_LENGTH, text, re.I)
    groups = _two_groups(text)
    half: List[Atom] = []
    if not groups and length:
        groups = _two_groups("strings that " + text[length.end():])
        if groups:
            _, half = _conditions(_body(length[1]), quoted)
    if groups:
        (_, first), (_, second) = (_conditions(_body(part), quoted) for part in groups)
        alphabet = _alphabet(first + second + half, declared)
        spec = LogicSpec(logic_type="OR", alphabet=list(alphabet), children=[
            LogicSpec(logic_type="AND", alphabet=list(alphabet), children=[_spec(a, alphabet) for a in group])
            for group in (first, second)])
        check_spec(spec)
        for group in spec.children:
            _check_satisfiable(group)
        # "of length at least 4 that ..., or ..." may cover one half or both. It is read
        # only where both halves force that length anyway, so either reading is the same.
        for atom in half:
            longer = LogicSpec(logic_type="NOT", alphabet=list(alphabet), children=[_spec(atom, alphabet)])
            if any(_has_a_string(LogicSpec(logic_type="AND", alphabet=list(alphabet), children=[group, longer]))
                   for group in spec.children):
                _fail("It is not clear whether the length is meant for both halves. Please state it in each one.")
        return spec

    body = _body(text)
    whole = _whole_sentence(body, quoted, declared)
    if whole is not None:
        check_spec(whole)
        if not any(re.fullmatch(asked, body, re.I) for asked in (_NOTHING, _NEVER)):  # empty on request
            _check_satisfiable(whole)
        return whole
    balanced = _balanced(re.sub(r"\u00a7(\d+)\u00a7", lambda m: quoted[int(m[1])], body))
    if balanced:
        alphabet = _alphabet([balanced], declared)
        if set(alphabet) != set(balanced.pattern):
            _fail("Comparing how often two patterns occur is not a regular language over this alphabet.")
        spec = _spec(balanced, alphabet)
        check_spec(spec)
        return spec
    _check_not_regular(body)

    exclusive = re.fullmatch(r"(.+?),? and not both", body, re.I)
    if exclusive:
        body = exclusive[1]
    if re.search(r",", body):
        raise NotUnderstood(f"Please join conditions with \"and\" or \"or\" instead of commas. {_EXAMPLES}")

    operator, atoms = _conditions(body, quoted)
    alphabet = _alphabet(atoms, declared)
    _limit_palindromes(operator, atoms)
    children = [_spec(atom, alphabet) for atom in atoms]
    spec = children[0] if len(children) == 1 else LogicSpec(
        logic_type=operator, alphabet=list(alphabet), children=children)
    if exclusive:
        if operator != "OR" or len(atoms) != 2 or any(atom.negated for atom in atoms):
            _fail("\"but not both\" goes with two conditions joined by \"or\".")
        both = LogicSpec(logic_type="AND", alphabet=list(alphabet), children=[c.model_copy(deep=True) for c in children])
        spec = LogicSpec(logic_type="AND", alphabet=list(alphabet), children=[
            spec, LogicSpec(logic_type="NOT", alphabet=list(alphabet), children=[both])])
    check_spec(spec)
    if spec.logic_type == "AND":
        _check_satisfiable(spec)
    return spec
