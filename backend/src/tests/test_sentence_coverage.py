"""
The kinds of sentence a student meets in an automata course, each checked
word by word against a plain Python statement of what the sentence means.
"""
import itertools

import pytest

from core.analyst import AnalystAgent
from core.architect import ArchitectAgent
from core.limits import PromptError
from core.teaching.meanings import tracker_for
from core.validator import DeterministicValidator

analyst = AnalystAgent(model_name="unused")
architect = ArchitectAgent(model_name="unused")
validator = DeterministicValidator()

OCTAL, DECIMAL, HEX = "01234567", "0123456789", "0123456789abcdef"


def places(s, pattern):
    """Occurrences of pattern, overlapping ones included."""
    return sum(s.startswith(pattern, i) for i in range(len(s)))


def words(alphabet, pattern_symbols):
    """Every short word: in full for a small alphabet, over the symbols that matter for a large one."""
    used = alphabet if len(alphabet) <= 3 else "".join(sorted(set(pattern_symbols + alphabet[0] + alphabet[-1])))
    longest = 9 if len(used) == 2 else 6 if len(used) == 3 else 4
    return ["".join(w) for n in range(longest + 1) for w in itertools.product(used, repeat=n)]


def run(dfa, word):
    state = dfa.start_state
    for symbol in word:
        state = dfa.transitions[state][symbol]
    return state in dfa.accept_states


def explained(spec, word):
    """What the step-by-step explanation says about a word."""
    tracker = tracker_for(spec, spec.alphabet)
    state = tracker.start
    for symbol in word:
        after = tracker.step(state, symbol)
        tracker.reason(state, symbol, after)
        state = after
    assert all(str(fact) for fact in tracker.facts(state))
    return tracker.accepts(state)


SENTENCES = [
    # remainders of a count and of the length
    ("binary strings where the number of 1s is congruent to 2 mod 5", "01", "1", lambda s: s.count("1") % 5 == 2),
    ("strings over {a,b} where the number of a's is equivalent to 1 (mod 3)", "ab", "a",
     lambda s: s.count("a") % 3 == 1),
    ("strings whose length leaves remainder 1 when divided by 3", "01", "1", lambda s: len(s) % 3 == 1),
    ("ternary strings in which the number of 2s leaves a remainder of 1 on division by 4", "012", "2",
     lambda s: s.count("2") % 4 == 1),
    ("strings of length congruent to 0 modulo 4", "01", "1", lambda s: len(s) % 4 == 0),
    ("binary strings of length other than 3", "01", "1", lambda s: len(s) != 3),
    # even, odd and multiples of a count
    ("binary strings with even numbers of 1s", "01", "1", lambda s: s.count("1") % 2 == 0),
    ("binary strings with odd 0s", "01", "0", lambda s: s.count("0") % 2 == 1),
    ("strings over {a,b} with a multiple of 3 a's", "ab", "a", lambda s: s.count("a") % 3 == 0),
    ("decimal strings with a multiple of 3 4s", DECIMAL, "4", lambda s: s.count("4") % 3 == 0),
    # the remainder of the value
    ("binary numbers congruent to 2 mod 5", "01", "1", lambda s: int(s or "0", 2) % 5 == 2),
    ("binary numbers leaving a remainder of 2 when divided by 5", "01", "1", lambda s: int(s or "0", 2) % 5 == 2),
    ("binary strings whose value mod 5 is 2", "01", "1", lambda s: int(s or "0", 2) % 5 == 2),
    ("ternary numbers that leave remainder 1 when divided by 4", "012", "1", lambda s: int(s or "0", 3) % 4 == 1),
    ("octal numbers congruent to 3 mod 7", OCTAL, "3", lambda s: int(s or "0", 8) % 7 == 3),
    ("hexadecimal numbers with remainder 5 when divided by 6", HEX, "5", lambda s: int(s or "0", 16) % 6 == 5),
    # other number bases
    ("octal numbers divisible by 3", OCTAL, "3", lambda s: int(s or "0", 8) % 3 == 0),
    ("even hexadecimal numbers", HEX, "1", lambda s: int(s or "0", 16) % 2 == 0),
    ("odd ternary numbers", "012", "1", lambda s: int(s or "0", 3) % 2 == 1),
    # a symbol at one place
    ("binary strings whose second symbol is 1", "01", "1", lambda s: len(s) >= 2 and s[1] == "1"),
    ("strings over {a,b} in which the third letter is b", "ab", "b", lambda s: len(s) >= 3 and s[2] == "b"),
    ("binary strings with 1 as the third symbol from the end", "01", "1", lambda s: len(s) >= 3 and s[-3] == "1"),
    ("binary strings whose 3rd symbol from the right end is 1", "01", "1", lambda s: len(s) >= 3 and s[-3] == "1"),
    ("binary strings whose third symbol from the left end is 1", "01", "1", lambda s: len(s) >= 3 and s[2] == "1"),
    ("binary strings in which the second last symbol is 0", "01", "0", lambda s: len(s) >= 2 and s[-2] == "0"),
    ("strings whose penultimate character is a over {a,b}", "ab", "a", lambda s: len(s) >= 2 and s[-2] == "a"),
    ("binary strings whose second symbol is not 1", "01", "1", lambda s: not (len(s) >= 2 and s[1] == "1")),
    # how often a pattern occurs
    ("binary strings with exactly 2 occurrences of 11", "01", "1", lambda s: places(s, "11") == 2),
    ("binary strings with at least two occurrences of 010", "01", "01", lambda s: places(s, "010") >= 2),
    ("binary strings containing 00 at most once", "01", "0", lambda s: places(s, "00") <= 1),
    ("strings over {a,b} with no more than 3 occurrences of ab", "ab", "ab", lambda s: places(s, "ab") <= 3),
    ("hexadecimal strings with exactly one occurrence of 'af'", HEX, "af", lambda s: places(s, "af") == 1),
    # prefixes, suffixes and patterns that appear
    ("binary strings with 01 as a prefix", "01", "01", lambda s: s.startswith("01")),
    ("strings over {a,b} having ab as its suffix", "ab", "ab", lambda s: s.endswith("ab")),
    ("binary strings in which 110 appears", "01", "10", lambda s: "110" in s),
    # first and last symbols
    ("octal strings that start and end with the same symbol", OCTAL, "1", lambda s: s != "" and s[0] == s[-1]),
    ("hexadecimal strings that start and end with different symbols", HEX, "1",
     lambda s: s != "" and s[0] != s[-1]),
    ("binary strings whose first and last symbols are different", "01", "1", lambda s: s != "" and s[0] != s[-1]),
    ("ternary strings that start and end with 1", "012", "1", lambda s: s[:1] == "1" and s[-1:] == "1"),
    ("decimal strings that start and end with the same symbol", DECIMAL, "1", lambda s: s != "" and s[0] == s[-1]),
    ("strings that start and end with different symbols and have even length", "01", "1",
     lambda s: s != "" and s[0] != s[-1] and len(s) % 2 == 0),
    # exclusions and combinations
    ("all binary strings except the empty string", "01", "1", lambda s: s != ""),
    ("binary strings that neither start with 0 nor end with 1", "01", "01",
     lambda s: not s.startswith("0") and not s.endswith("1")),
    ("strings over {a,b} which neither contain aa nor contain bb", "ab", "ab",
     lambda s: "aa" not in s and "bb" not in s),
    ("binary numbers divisible by 3 that end with 1", "01", "1",
     lambda s: int(s or "0", 2) % 3 == 0 and s.endswith("1")),
    ("binary numbers divisible by 3 with an even number of 1s", "01", "1",
     lambda s: int(s or "0", 2) % 3 == 0 and s.count("1") % 2 == 0),
    ("binary numbers divisible by 3 of even length", "01", "1",
     lambda s: int(s or "0", 2) % 3 == 0 and len(s) % 2 == 0),
    ("binary strings where the third symbol from the end is 1 or the length is congruent to 0 mod 3", "01", "1",
     lambda s: (len(s) >= 3 and s[-3] == "1") or len(s) % 3 == 0),
]


@pytest.mark.parametrize("sentence,alphabet,pattern,meaning", SENTENCES, ids=[s[0] for s in SENTENCES])
def test_sentence_means_what_it_says(sentence, alphabet, pattern, meaning):
    spec = analyst.analyze(sentence)
    assert "".join(sorted(spec.alphabet)) == alphabet
    dfa = architect.design(spec)
    wrong = [w for w in words(alphabet, pattern) if run(dfa, w) != meaning(w)]
    assert wrong[:5] == []
    # the separate checker and the step-by-step explanation agree with the machine
    assert validator.validate(dfa, spec) == (True, "Passed")
    for word in words(alphabet, pattern)[:200]:
        assert explained(spec, word) == meaning(word), word
        assert validator.get_truth(word, spec) == meaning(word), word


STILL_REFUSED = [
    "binary strings other than 01",                      # the one string, or the pattern?
    "multiple of 3 ones",                                # no verb to say what is a multiple
    "binary numbers congruent to 5 mod 5",
    "binary numbers congruent to 2 mod 0",
    "strings over {a,b} whose value mod 3 is 1",         # letters have no value
    "strings with at least 0 occurrences of 11",
    "binary strings whose ninth symbol is 1",
    "binary strings whose 8th last symbol is 1 and third symbol is 0 or length is 3",
    "binary strings whose third last symbol from the end is 1",
    "strings that neither start with 0 nor end with 1 or contain 11",
    "strings that neither start nor end with 1",
    "binary numbers divisible by 3 that end with 1 or contain 11",
]


@pytest.mark.parametrize("sentence", STILL_REFUSED)
def test_unclear_sentence_is_still_refused(sentence):
    with pytest.raises(ValueError) as error:
        architect.design(analyst.analyze(sentence))
    assert 0 < len(str(error.value)) < 300


def test_far_from_the_end_is_refused_before_building():
    with pytest.raises(PromptError):
        architect.design(analyst.analyze("binary strings whose 8th symbol from the end is 1 "
                                         "and the number of 1s is divisible by 50"))


# Each of these was once accepted and drawn as something it does not say.
MUST_NOT_BE_GUESSED = [
    # a "not" in front of two conditions
    "binary strings that do not represent numbers divisible by 3 that end with 1",
    "binary strings that are not numbers divisible by 3 that end with 1",
    "not numbers divisible by 3 that end with 1",
    "strings that do not represent binary numbers divisible by 4 that start with 1",
    "binary strings that are not numbers divisible by 3 that do not contain 11",
    # a remainder of the value, beside a symbol that is only mentioned
    "binary numbers containing 0 that leave remainder 1 when divided by 3",
    "binary numbers containing 0 that are congruent to 0 mod 3",
    "binary numbers with 1 that leave remainder 1 when divided by 3",
    "ternary numbers having 2 that have remainder 1 when divided by 4",
    # no alphabet to read "letters" or "digits" from
    "strings whose first and last letters are different",
    "strings that start and end with a different letter",
    "strings that start and end with different digits",
    # where does the exception end?
    "all binary strings except the empty string or those that end with 1",
    "all binary strings except the empty string or end with 1",
    "binary strings except the empty string or of even length",
    "all binary strings except the empty string and those that end with 1",
    "binary strings except the empty string and at most 4",
    # a number that belongs to nothing
    "strings that start and end with different symbols and at most 4",
    # too many states from one condition
    f"binary strings with at least 100 occurrences of '{'1' * 46}'",
]


@pytest.mark.parametrize("sentence", MUST_NOT_BE_GUESSED)
def test_sentence_with_no_single_reading_is_refused(sentence):
    with pytest.raises(ValueError) as error:
        architect.design(analyst.analyze(sentence))
    assert 0 < len(str(error.value)) < 300
    assert "mod~" not in str(error.value)


def test_long_pattern_may_be_counted_often_enough_to_fit():
    pattern = "1" * 48
    spec = analyst.analyze(f"binary strings with at most 30 occurrences of '{pattern}'")
    assert spec.target == f"{pattern}:30"
    assert len(architect.design(spec).states) <= 2000


def test_length_not_equal_to_is_read():
    dfa = architect.design(analyst.analyze("binary strings of length not equal to 3"))
    assert [run(dfa, "0" * n) for n in range(6)] == [True, True, True, False, True, True]


def test_exception_at_the_end_is_read():
    dfa = architect.design(analyst.analyze("binary strings of even length except the empty string"))
    assert [run(dfa, "0" * n) for n in range(5)] == [False, False, True, False, True]


@pytest.mark.parametrize("sentence", ["binary strings except the empty string",
                                      "all binary strings other than the empty word",
                                      "all binary numbers except the empty string",
                                      "binary inputs other than the empty string"])
def test_every_string_but_the_empty_one(sentence):
    dfa = architect.design(analyst.analyze(sentence))
    assert [run(dfa, "1" * n) for n in range(3)] == [False, True, True]


@pytest.mark.parametrize("sentence,lengths", [
    ("binary strings of even length other than the empty string", [False, False, True, False, True]),
    ("binary strings whose length is not equal to 3", [True, True, True, False, True]),
])
def test_exclusion_worded_another_way(sentence, lengths):
    dfa = architect.design(analyst.analyze(sentence))
    assert [run(dfa, "0" * n) for n in range(5)] == lengths
