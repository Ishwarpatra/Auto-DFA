"""
The wording of textbooks and question papers, rewritten into the wording the
parser's rules read. Every rewrite keeps the meaning. A sentence that could be
read two ways is left as it is, so that the parser refuses it.
"""
import re

_FLAGS = re.IGNORECASE

_SYMBOL = r"[0-9a-z]"
_PATTERN = r"(?:\u00a7\d+\u00a7|[0-9]+|[abc]+)"
_SMALL = {"two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8",
          "nine": "9", "ten": "10"}
_ORDINAL = r"(?:second|third|fourth|fifth|sixth|seventh|eighth|[2-8](?:nd|rd|th)|penultimate)"
_END = r"(?: from (?:the )?(?:(?:right|left) )?(?:end|start|beginning|right|left))"
# "value" words that all mean the number a string spells
_VALUE = r"(?:(?:equivalent (?:integer|number|value|decimal))|(?:(?:decimal|integer|numeric) )?(?:equivalent|value))"
_DIVIDES = r"(?=(?:is )?(?:not )?(?:divisible|(?:a )?multiples?)\b)"
_STRING = r"(?:strings?|words?)"
_SUBJECT_ONLY = (r"(?:(?:the )?(?:set|language) of )?(?:(?:all|the) )*(?:(?:binary|ternary|octal|decimal|hexadecimal|hex) )?"
                 rf"{_STRING} (?:(?:that|which) )?")


def _listed_symbols(text: str) -> str:
    """"(input symbols are 0,1,2)" states the alphabet."""
    return re.sub(r"\(\s*(?:the )?(?:string|input) symbols are ([0-9a-z](?:\s*,\s*[0-9a-z])+)\s*\)", r"over {\1}",
                  text, flags=_FLAGS)


def _rewrite(pattern: str, replacement, text: str) -> str:
    return re.sub(pattern, replacement, text, flags=_FLAGS)


def before_alphabets(text: str) -> str:
    """What has to be in place before the alphabet is taken out of the sentence."""
    text = _listed_symbols(text)
    return _rewrite(r"\balphabet set(?= \{)", "alphabet", text)


def plain(text: str, declared: bool) -> str:
    """
    The request in plain wording. Quoted patterns are markers by now, and
    "declared" says that the sentence named its alphabet.
    """
    # "accepts a binary string iff it ...": the strings are the ones that do
    text = _rewrite(
        r"^((?:(?:please|design|construct|build|draw|a|an|the|dfa|automaton|machine|that|which|to|for) )*)"
        r"(?:accepts?|recogni[sz]es?) (?:a |an )?((?:binary|ternary|decimal) )?(?:string|word|input) "
        r"(?:if and only if|iff|exactly when|if) ", r"\1\2strings where ", text)
    text = _rewrite(rf"\b({_STRING}) w\b", r"\1", text)
    text = _rewrite(rf"\bsuch that w (?=(?:starts?|ends?|contains?|has)\b)", "that ", text)
    text = _rewrite(r"\bin which\b", "where", text)
    text = _rewrite(r"\bsuch that (?=(?:the )?(?:digits|symbols|letters)\b)", "where ", text)

    # numbers
    text = _rewrite(r"\bnon-?negative (?=(?:integers|numbers)\b)", "", text)
    text = _rewrite(rf"\b{_STRING} of binary (?:symbols|digits)\b", "binary strings", text)
    text = _rewrite(r"\bbinary representations? of (?:the )?(?:integers|numbers)\b", "binary numbers", text)
    # "strings whose decimal value ..." does not say what the strings are written in
    base = r"(binary )" + ("?" if declared else "")
    text = _rewrite(rf"\b{base}(numbers|integers) whose {_VALUE} {_DIVIDES}", r"\1\2 ", text)
    text = _rewrite(rf"\b{base}{_STRING} (?:such that (?:its|the)|whose) {_VALUE} {_DIVIDES}", r"\1numbers ", text)
    text = _rewrite(r" ?\(as (?:integers|numbers|digits)\)", "", text)
    text = _rewrite(r"\bsum of (?:(?:the|its) )?symbols\b", "sum of the digits", text)
    for word, digits in _SMALL.items():
        text = _rewrite(rf"\b(divisible by|multiple of|length(?: (?:at least|at most|exactly))?) {word}\b",
                        rf"\1 {digits}", text)

    # lengths
    text = _rewrite(rf"\b(length(?: of)?) (\d+) or (?:more|greater|longer)\b(?= (?:where|such|with|that|which|over)\b|,)",
                    r"\1 at least \2", text)
    text = _rewrite(r"(\blength (?:(?:at least|at most|exactly) )?\d+), "
                    r"(?=(?:starting|ending|having|containing|beginning|with)\b)", r"\1 and ", text)

    # "1 in second position" is "1 as the second symbol"
    text = _rewrite(rf"\b(?:(?:the|a) )?(?:symbol )?({_SYMBOL}) (?:in|at) (?:the )?({_ORDINAL}) position({_END})?"
                    rf"(?: of (?:the|each) string)?", r"\1 as the \2 symbol\3", text)
    text = _rewrite(rf"(?:\b(?:that|which) )?\b(?:contains?|containing) (?={_SYMBOL} as the {_ORDINAL} symbol)",
                    "with ", text)
    text = _rewrite(r"\b(right|left)(?:[- ]hand)? (?:side|end)\b", r"\1 end", text)

    # order and neighbours
    text = _rewrite(rf"\b(every|each) ({_SYMBOL}) is (?:(?:immediately|directly|just) )?preceded(?: by)? and "
                    rf"(?:(?:immediately|directly|just) )?followed by (?:an? )?({_SYMBOL})\b",
                    r"\1 \2 has \3 just before and after it", text)
    text = _rewrite(rf"\b(every|each) ({_SYMBOL}) is (?:immediately|directly|just) preceded by (?:an? )?({_SYMBOL})\b",
                    r"\1 \2 has \3 just before it", text)
    text = _rewrite(rf"({_PATTERN}) in (?:it|the string) (?=(?:is )?(?:(?:immediately|directly) )?followed\b)",
                    r"\1 ", text)
    text = _rewrite(r"\bfollowed (immediately|directly) by\b", r"\1 followed by", text)
    text = _rewrite(rf"\ball (?:the )?({_SYMBOL})'?s precede (?:all )?(?:the )?({_SYMBOL})'?s\b",
                    r"all \1 come before all \2", text)
    text = _rewrite(r"\b(digits|symbols|letters) (?:in (?:w|it|the string|each string) )?appear in (?=(?:non|ascending))",
                    r"\1 are in ", text)

    # repeated patterns
    text = _rewrite(r"\b(pairs? of )(?:two )(?=(?:consecutive|adjacent)\b)", r"\1", text)
    text = _rewrite(rf"\b(contains?|containing) ({_PATTERN}) (or|and) ({_PATTERN}) as (?:a )?sub-?strings?\b",
                    r"\1 \2 \3 \4", text)

    # "that contain neither aa nor bb", "neither containing 01 nor 10": neither one
    text = _rewrite(rf"^({_SUBJECT_ONLY})(?:neither (?:contains?|containing)|(?:contains?|containing) neither) "
                    rf"({_PATTERN}) nor ({_PATTERN})(?: as (?:a )?sub-?strings?)?$",
                    r"\1do not contain \2 and do not contain \3", text)
    text = _rewrite(r"\bthat that\b", "that", text)
    return re.sub(r"\s+", " ", text).strip()


# "the first three symbols are the same, but different from the last"
FIRST_ALIKE_LAST_UNLIKE = (
    rf"(?:(?:all|the) )*(?:(?P<base>binary) )?{_STRING} (?:of length at least (?P<least>\d+) )?(?:and )?(?:where|whose) "
    r"(?:the )?(?:leftmost|first) (?P<k>\d+|two|three|four|five) (?:symbols|letters|digits|characters|bits) "
    r"are the same,?(?: and)?(?: but)? (?:are )?different from the (?:rightmost|last) "
    r"(?:symbol|letter|digit|character|bit)")
