"""
English prompts and the languages they describe (roadmap R2).

Every expected language is a Python predicate written here. Nothing is taken from
the parser's reading: the DFA is built from the prompt and compared with the
predicate on all strings up to MAX_LENGTH, which is more than the states of any
machine in this file plus those of its reference.

test_prompt_correctness.py and test_clause_matrix.py hold the earlier cases; the
wordings here are ones they do not use.
"""

import pytest

import reference
from core.analyst import AnalystAgent
from core.architect import ArchitectAgent
from core.limits import PromptError

analyst = AnalystAgent(model_name="test")
MAX_LENGTH = 9


@pytest.fixture(scope="module")
def architect():
    return ArchitectAgent(model_name="test")


def first_wrong_word(architect, prompt, predicate, alphabet="01"):
    """The shortest string the DFA for this prompt gets wrong, or None."""
    dfa = architect.design(analyst.analyze(prompt))
    assert sorted(dfa.alphabet) == sorted(alphabet), f"alphabet {dfa.alphabet} for {prompt!r}"
    longest = MAX_LENGTH if len(alphabet) == 2 else 6
    for word in reference.words(alphabet, longest):
        if reference.run(dfa, word) != predicate(word):
            return word
    return None


def negate(predicate):
    return lambda s: not predicate(s)


# ---------------------------------------------------------------------------
# One condition, many ways of saying it and of denying it
# ---------------------------------------------------------------------------

# (verb: "it ...s", plain verb, "...ing" form, object, predicate)
VERBS = [
    ("starts with", "start with", "starting with", "10", lambda s: s.startswith("10")),
    ("begins with", "begin with", "beginning with", "'01'", lambda s: s.startswith("01")),
    ("ends with", "end with", "ending with", "01", lambda s: s.endswith("01")),
    ("terminates in", "terminate in", "terminating in", "11", lambda s: s.endswith("11")),
    ("contains", "contain", "containing", "110", lambda s: "110" in s),
    ("includes", "include", "including", "'00'", lambda s: "00" in s),
]
SUBJECTS = [
    "strings that ", "all strings which ", "words that ", "binary strings that ",
    "Design a DFA that accepts strings that ",
]
PLURAL_DENIALS = [
    "do not", "don't", "never", "cannot", "can't", "must not", "should not", "may not", "will not",
]


def paraphrases(verb_s, verb, verb_ing, target, predicate):
    """(prompt, expected language) for one condition."""
    denied = negate(predicate)
    for subject in SUBJECTS:
        yield f"{subject}{verb} {target}", predicate
        for denial in PLURAL_DENIALS:
            yield f"{subject}{denial} {verb} {target}", denied
    yield f"{verb_s} {target}", predicate
    yield f"{verb_ing} {target}", predicate
    for wording in (f"does not {verb}", f"doesn't {verb}", f"never {verb_s}", f"not {verb_ing}",
                    f"the string does not {verb}"):
        yield f"{wording} {target}", denied


@pytest.mark.parametrize("condition", VERBS, ids=[v[0] for v in VERBS])
def test_every_paraphrase_and_denial_of_a_pattern_condition(architect, condition):
    wrong = [(prompt, first_wrong_word(architect, prompt, expected))
             for prompt, expected in paraphrases(*condition)]
    assert [w for w in wrong if w[1] is not None] == []


ones = lambda s: s.count("1")

COMPARISONS = [
    ("at least", lambda a, b: a >= b), ("at most", lambda a, b: a <= b), ("exactly", lambda a, b: a == b),
    ("more than", lambda a, b: a > b), ("fewer than", lambda a, b: a < b), ("less than", lambda a, b: a < b),
    ("greater than", lambda a, b: a > b), ("no more than", lambda a, b: a <= b),
    ("no fewer than", lambda a, b: a >= b), ("not more than", lambda a, b: a <= b),
    (">=", lambda a, b: a >= b), ("<=", lambda a, b: a <= b), (">", lambda a, b: a > b),
    ("<", lambda a, b: a < b), ("\u2265", lambda a, b: a >= b), ("\u2264", lambda a, b: a <= b),
]
# (wording with a comparison {c}, what is measured)
MEASURES = [
    ("length is {c} 2", len),
    ("the length is {c} 2", len),
    ("length of the string is {c} 2", len),
    ("strings of length {c} 2", len),
    ("strings whose length is {c} 2", len),
    ("strings with {c} 2 characters", len),
    ("strings with {c} 2 symbols", len),
    ("number of 1s is {c} 2", ones),
    ("the number of 1s in the string is {c} 2", ones),
    ("strings with {c} 2 1s", ones),
    ("strings containing {c} 2 ones", ones),
    ("strings that have {c} 2 occurrences of 1", ones),
]


@pytest.mark.parametrize("wording,measure", MEASURES, ids=[m[0] for m in MEASURES])
def test_every_comparison_with_every_measure(architect, wording, measure):
    wrong = []
    for comparison, holds in COMPARISONS:
        prompt = wording.format(c=comparison)
        word = first_wrong_word(architect, prompt, lambda s: holds(measure(s), 2))
        if word is not None:
            wrong.append((prompt, word))
    assert wrong == []


# ---------------------------------------------------------------------------
# Single wordings
# ---------------------------------------------------------------------------

def value(word, base=2):
    return int(word, base) if word else 0


zeros = lambda s: s.count("0")

TABLE = [
    # leading words
    ("I want a machine that accepts strings which don't include 010", "01", lambda s: "010" not in s),
    ("accepts only binary strings with an even number of 1s", "01", lambda s: ones(s) % 2 == 0),
    ("only starts with 1", "01", lambda s: s.startswith("1")),
    # other ways of saying "not"
    ("strings that doesnt end with 10", "01", lambda s: not s.endswith("10")),
    ("strings that shouldn't contain 11", "01", lambda s: "11" not in s),
    ("strings which mustn't begin with 00", "01", lambda s: not s.startswith("00")),
    ("strings lacking 00", "01", lambda s: "00" not in s),
    ("strings that avoid 101", "01", lambda s: "101" not in s),
    ("strings free from 11", "01", lambda s: "11" not in s),
    ("strings excluding the substring 01", "01", lambda s: "01" not in s),
    ("strings that do not have 1 as a substring", "01", lambda s: "1" not in s),
    ("strings not ending in 00", "01", lambda s: not s.endswith("00")),
    ("strings whose length is not divisible by 3", "01", lambda s: len(s) % 3 != 0),
    ("strings whose length is not even", "01", lambda s: len(s) % 2 == 1),
    ("strings whose length is never 2", "01", lambda s: len(s) != 2),
    ("strings where the number of 1s is not even", "01", lambda s: ones(s) % 2 == 1),
    ("strings where the number of 1s is not 2", "01", lambda s: ones(s) != 2),
    ("strings where the number of 1s is not at least 2", "01", lambda s: ones(s) < 2),
    ("strings where the number of 1s is not greater than 2", "01", lambda s: ones(s) <= 2),
    ("strings where the number of 1s is not less than 2", "01", lambda s: ones(s) >= 2),
    ("length != 2", "01", lambda s: len(s) != 2),
    ("number of 1s != 2", "01", lambda s: ones(s) != 2),
    ("number of 0s % 3 = 1", "01", lambda s: zeros(s) % 3 == 1),
    ("length % 3 != 1", "01", lambda s: len(s) % 3 != 1),
    ("number of 1s is not between 1 and 3", "01", lambda s: not 1 <= ones(s) <= 3),
    ("length is not between 2 and 4", "01", lambda s: not 2 <= len(s) <= 4),
    ("strings without at least two 1s", "01", lambda s: ones(s) < 2),
    ("strings not containing exactly two 0s", "01", lambda s: zeros(s) != 2),
    ("does not contain more than one 1", "01", lambda s: ones(s) <= 1),
    ("does not contain fewer than two 1s", "01", lambda s: ones(s) >= 2),
    ("strings with not less than three 0s", "01", lambda s: zeros(s) >= 3),
    ("not a multiple of 3", "01", lambda s: value(s) % 3 != 0),
    ("not evenly divisible by 4", "01", lambda s: value(s) % 4 != 0),
    ("product of the digits is not even", "01", lambda s: "0" not in s),
    ("binary numbers that are not multiples of 5", "01", lambda s: value(s) % 5 != 0),
    ("numbers that are not odd", "01", lambda s: value(s) % 2 == 0),
    ("binary strings whose value is not divisible by 4", "01", lambda s: value(s) % 4 != 0),
    # "not" followed by more conditions
    ("starts with 10 and does not end with 01", "01", lambda s: s.startswith("10") and not s.endswith("01")),
    ("does not start with 10 or does not end with 01", "01",
     lambda s: not s.startswith("10") or not s.endswith("01")),
    ("does not contain 00 and does not contain 11", "01", lambda s: "00" not in s and "11" not in s),
    ("ends with 1 or does not contain 0", "01", lambda s: s.endswith("1") or "0" not in s),
    ("strings that do not contain 00 and has an even number of 1s", "01",
     lambda s: "00" not in s and ones(s) % 2 == 0),
    ("strings that do not start with 1 and its length is even", "01",
     lambda s: not s.startswith("1") and len(s) % 2 == 0),
    ("strings without 11 and of length 3", "01", lambda s: "11" not in s and len(s) == 3),
    ("strings that don't contain 11 but start with 1", "01", lambda s: "11" not in s and s.startswith("1")),
    ("strings that don't contain 11 and which end with 0", "01", lambda s: "11" not in s and s.endswith("0")),
    ("starts with 1 and does not contain 00 and ends with 0", "01",
     lambda s: s.startswith("1") and "00" not in s and s.endswith("0")),
    # counts
    ("contains 1 more than twice", "01", lambda s: ones(s) > 2),
    ("contains 1 no more than twice", "01", lambda s: ones(s) <= 2),
    ("contains 1 less than twice", "01", lambda s: ones(s) < 2),
    ("contains 1 exactly once", "01", lambda s: ones(s) == 1),
    ("does not contain 1 exactly twice", "01", lambda s: ones(s) != 2),
    ("strings containing three or more 0s", "01", lambda s: zeros(s) >= 3),
    ("strings having two or fewer 1s", "01", lambda s: ones(s) <= 2),
    ("at least one one", "01", lambda s: ones(s) >= 1),
    ("odd count of 0s", "01", lambda s: zeros(s) % 2 == 1),
    ("the number of ones is odd", "01", lambda s: ones(s) % 2 == 1),
    ("strings in which the number of 0s is a multiple of 3", "01", lambda s: zeros(s) % 3 == 0),
    ("number of 1s is at least 2 or at most 0", "01", lambda s: ones(s) >= 2 or ones(s) == 0),
    # length
    ("strings with length > 1 and < 4", "01", lambda s: 1 < len(s) < 4),
    ("strings with length at least two but less than five", "01", lambda s: 2 <= len(s) < 5),
    ("length is at most 1 or at least 3", "01", lambda s: len(s) <= 1 or len(s) >= 3),
    ("length is at least 1 and not more than 3", "01", lambda s: 1 <= len(s) <= 3),
    ("words that are not shorter than 2", "01", lambda s: len(s) >= 2),
    ("words no shorter than 3", "01", lambda s: len(s) >= 3),
    ("strings with length zero", "01", lambda s: s == ""),
    ("length is not 0", "01", lambda s: s != ""),
    ("strings of odd length and end in 1", "01", lambda s: len(s) % 2 == 1 and s.endswith("1")),
    ("empty string or ends with 1", "01", lambda s: s == "" or s.endswith("1")),
    # beginnings, endings, substrings
    ("first symbol is 0 and last symbol is 1", "01", lambda s: s.startswith("0") and s.endswith("1")),
    ("the last bit is not 1", "01", lambda s: not s.endswith("1")),
    ("strings having suffix 110", "01", lambda s: s.endswith("110")),
    ("strings with prefix 1 and suffix 0", "01", lambda s: s.startswith("1") and s.endswith("0")),
    ("contains the pattern 101", "01", lambda s: "101" in s),
    ("contains 01, or 10", "01", lambda s: "01" in s or "10" in s),
    ("starts with the digit 0", "01", lambda s: s.startswith("0")),
    ("ends with a 1 or a 0", "01", lambda s: s != ""),
    ("starts with a b", "ab", lambda s: s.startswith("b")),
    ("starts with an 'a'", "ab", lambda s: s.startswith("a")),
    ("ends with the letter b", "ab", lambda s: s.endswith("b")),
    ("the last letter is a", "ab", lambda s: s.endswith("a")),
    # runs
    ("no three consecutive zeros", "01", lambda s: "000" not in s),
    ("never has three consecutive 1s", "01", lambda s: "111" not in s),
    ("does not have 3 adjacent 0s", "01", lambda s: "000" not in s),
    ("no consecutive ones and no consecutive zeros", "01", lambda s: "11" not in s and "00" not in s),
    ("two consecutive zeros or two consecutive ones", "01", lambda s: "00" in s or "11" in s),
    ("no consecutive a's", "ab", lambda s: "aa" not in s),
    # divisibility and products
    ("divisible by two", "01", lambda s: value(s) % 2 == 0),
    ("divisible by 3 and of even length", "01", lambda s: value(s) % 3 == 0 and len(s) % 2 == 0),
    ("contains 11 and divisible by 3", "01", lambda s: value(s) % 3 == 0 and "11" in s),
    ("numbers divisible by 3 and ending in 1", "01", lambda s: value(s) % 3 == 0 and s.endswith("1")),
    ("number of 1s is even and binary value is divisible by 3", "01",
     lambda s: value(s) % 3 == 0 and ones(s) % 2 == 0),
    ("multiple of 4 or multiple of 6", "01", lambda s: value(s) % 4 == 0 or value(s) % 6 == 0),
    ("odd product", "01", lambda s: "0" not in s),
    # named alphabets
    ("over {2,1,0}, divisible by 4", "012", lambda s: value(s, 3) % 4 == 0),
    ("over {0,1,2}, even number of 2s", "012", lambda s: s.count("2") % 2 == 0),
    ("over {1,2,3}, the product of the digits is odd", "123", lambda s: "2" not in s),
    ("over {a,b,c}, does not contain 'ab' and ends with 'c'", "abc",
     lambda s: "ab" not in s and s.endswith("c")),
    ("strings over {x,y} with an even number of x", "xy", lambda s: s.count("x") % 2 == 0),
    ("\u03a3 = {a,b}, starts with a", "ab", lambda s: s.startswith("a")),
    ("over {a}, starts and ends with the same symbol", "a", lambda s: s != ""),
    ("over {0,1}, all strings", "01", lambda s: True),
]


@pytest.mark.parametrize("prompt,alphabet,predicate", TABLE, ids=[c[0] for c in TABLE])
def test_wording(architect, prompt, alphabet, predicate):
    assert first_wrong_word(architect, prompt, predicate, alphabet) is None


@pytest.mark.parametrize("prompt", [
    # not regular
    "strings in which the number of 0s is greater than the number of 1s",
    "as many 0s as 1s",
    "0s followed by the same number of 1s",
    "strings whose length is a prime number",
    "strings whose length is a perfect square",
    "strings whose second half repeats the first half",
    "strings that read the same backwards",
    # conditions this program cannot express, which must not be approximated
    "strings that do not contain 11 as a subsequence",
    "contains subsequence 01",
    "the third symbol is 0",
    "every 1 is preceded by 0",
    "0s and 1s alternate",
    "starts with 1 followed by any number of 0s",
    "strings of 0s followed by 1s",
    "at least two different symbols",
    "starts and ends with a different symbol",
    "strings that start and do not end with the same symbol",
    "strings not including both 00 and 11",
    "strings that do not include either 00 or 11",
])
def test_request_that_cannot_be_answered_is_refused(prompt):
    with pytest.raises(PromptError) as error:
        analyst.analyze(prompt)
    assert 0 < len(str(error.value)) < 300


# ---------------------------------------------------------------------------
# A19: clear sentences that used to be refused
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("prompt,predicate", [
    ("strings that are not empty", lambda s: s != ""),
    ("strings that are empty or end with 1", lambda s: s == "" or s.endswith("1")),
    ("strings that start with 0 and are not empty", lambda s: s.startswith("0")),
    ("non-empty strings with an even number of 1s", lambda s: s != "" and ones(s) % 2 == 0),
    ("non-empty strings that do not contain 11", lambda s: s != "" and "11" not in s),
    ("strings of odd length that end in 1", lambda s: len(s) % 2 == 1 and s.endswith("1")),
    ("odd-length strings containing 00", lambda s: len(s) % 2 == 1 and "00" in s),
    ("strings of even length with no 11", lambda s: len(s) % 2 == 0 and "11" not in s),
    ("zeros appear an even number of times", lambda s: zeros(s) % 2 == 0),
    ("even length and 1 appears an odd number of times", lambda s: len(s) % 2 == 0 and ones(s) % 2 == 1),
    ("0 appears an even number of times and 1 appears an odd number of times",
     lambda s: zeros(s) % 2 == 0 and ones(s) % 2 == 1),
    ("only strings not containing 1s", lambda s: "1" not in s),
    ("only those without 00", lambda s: "00" not in s),
    ("accepts only even length", lambda s: len(s) % 2 == 0),
])
def test_clear_sentence_is_answered(architect, prompt, predicate):
    assert first_wrong_word(architect, prompt, predicate) is None


# A18 and the limits of the new wordings: these have two readings, so they are refused.
@pytest.mark.parametrize("prompt", [
    "starts with 1 but never 11",
    "ends with 1 but never 11",
    "multiples of 2 and multiples of 3",
    # a bare number after "not": test_clause_matrix.py requires these to be refused
    "length is at least 1 but not 3",
    "divisible by 2 but not 4",
    "non-empty strings that end with 1 or 0",
    "strings of odd length that end in 1 or 00",
    "only strings containing 1s",
    "non-empty strings of 1s",
    "1 does not appear an even number of times",
    "0 and 1 appear an even number of times",
    "starts with 1 and 1 appears an odd number of times",
    "strings with 0s and 1s appear an even number of times",
    "strings with both 0 and 1 appear an even number of times",
    "strings with 0s or 1s appear an even number of times",
    "strings containing a or b appear an odd number of times",
    "strings that contain 0 and 1 appear an even number of times",
    "binary strings with 0s and 1s appear an even number of times",
    "even numbers and multiples of 3",
    "odd numbers and multiples of 3",
    "numbers divisible by 2 and multiples of 3",
    "ternary multiples of 2 and multiples of 3",
    "hexadecimal multiples of 2 and multiples of 3",
    "multiples of 3 and even numbers",
])
def test_a_sentence_with_two_readings_is_refused(prompt):
    with pytest.raises(PromptError):
        analyst.analyze(prompt)


# ---------------------------------------------------------------------------
# A leading "only" is never thrown away
# ---------------------------------------------------------------------------

def only(symbol):
    return lambda s: set(s) <= {symbol}


@pytest.mark.parametrize("prompt,alphabet,predicate", [
    ("only contains 1s", "01", only("1")),
    ("only has 0s", "01", only("0")),
    ("only with 1s", "01", only("1")),
    ("only containing zeros", "01", only("0")),
    ("that only includes 0s", "01", only("0")),
    ("a machine which only contains the symbol 0", "01", only("0")),
    ("accepts only containing 1s", "01", only("1")),
    ("Design a DFA which only contains a", "ab", only("a")),
    ("DFA that only has 'a'", "ab", only("a")),
])
def test_only_is_not_dropped(architect, prompt, alphabet, predicate):
    """A refusal is a correct outcome; an answer must be the strings made of that symbol."""
    try:
        word = first_wrong_word(architect, prompt, predicate, alphabet)
    except PromptError:
        return
    assert word is None, f"{prompt!r} is answered wrongly on {word!r}"



# Here "only" says which strings are accepted, so the condition after it is unchanged.
@pytest.mark.parametrize("prompt,predicate", [
    ("only strings ending in 1", lambda s: s.endswith("1")),
    ("accepts only strings ending in 01", lambda s: s.endswith("01")),
    ("a DFA that only accepts strings ending in 1", lambda s: s.endswith("1")),
    ("only accepts words that start with 0", lambda s: s.startswith("0")),
    ("only the strings that contain 1s", lambda s: "1" in s),
    ("accepts only those containing 00", lambda s: "00" in s),
    ("only those that end with 0", lambda s: s.endswith("0")),
    ("only strings with at least two 1s", lambda s: ones(s) >= 2),
    ("only binary strings with an even number of 1s", lambda s: ones(s) % 2 == 0),
    ("only starts with 1 and ends with 0", lambda s: s.startswith("1") and s.endswith("0")),
    ("only ending in 00", lambda s: s.endswith("00")),
    ("accepts only the empty string", lambda s: s == ""),
    ("only numbers divisible by 3", lambda s: value(s) % 3 == 0),
    ("only even numbers", lambda s: value(s) % 2 == 0),
    ("only multiples of 3", lambda s: value(s) % 3 == 0),
    ("only strings of length 3", lambda s: len(s) == 3),
    ("either starts with 0 or ends with 1", lambda s: s.startswith("0") or s.endswith("1")),
    ("both starts with 0 and ends with 1", lambda s: s.startswith("0") and s.endswith("1")),
])
def test_only_that_limits_which_strings_are_accepted(architect, prompt, predicate):
    assert first_wrong_word(architect, prompt, predicate) is None


@pytest.mark.parametrize("prompt", [
    # "only" may mean that every symbol is the one named
    "only contains 1s", "only has 0s", "only with 1s", "only containing zeros", "that only includes 0s",
    "a machine which only contains the symbol 0", "accepts only containing 1s", "Design a DFA which only contains a",
    "DFA that only has 'a'", "only contains the letter a", "only contains 00", "only accepts 1s",
    "a DFA that only accepts 0s", "accepts only 1s", "accepts only 01", "only an even number of 0s",
    "accepts only at least two 1s", "only length 3", "only of length 3", "accepts only strings with 0s",
    "only strings having 1s", "only those with 1s", "only words that have a's",
    "only strings with 1s and ending in 0", "only strings of 1s", "in binary, only contains 1s",
    # one half of "either ... or" or "both ... and" with the other joining word
    "either starts with 0 and ends with 1", "both starts with 0 or ends with 1",
    "starts with 0 and either ends with 1", "starts with 0 or both ends with 1",
    "either starts with 1", "both contains 00",
])
def test_an_only_that_is_not_understood_is_refused_outright(prompt):
    with pytest.raises(PromptError) as error:
        analyst.analyze(prompt)
    assert 0 < len(str(error.value)) < 300


# Other words that change the meaning are not skipped either.
@pytest.mark.parametrize("word", ["just", "solely", "exclusively", "merely", "nothing but", "exactly", "purely",
                                  "strictly", "simply"])
def test_other_limiting_words_are_not_skipped(word):
    for prompt in (f"{word} contains 1s", f"accepts {word} 1s", f"strings that {word} contain 1s",
                   f"{word} strings ending in 1", f"strings consisting of {word} 1s"):
        with pytest.raises(PromptError):
            analyst.analyze(prompt)
