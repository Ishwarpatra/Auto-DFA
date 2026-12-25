"""
Exercise sentences as students are set them, each checked word by word against a
plain Python statement of what it means.
"""
import pytest

from tests.test_sentence_coverage import analyst, architect, explained, run, validator, words

OCTAL, DECIMAL, HEX = "01234567", "0123456789", "0123456789abcdef"


def value(s, base=2):
    return int(s or "0", base)


def places(s, pattern):
    return sum(s.startswith(pattern, i) for i in range(len(s)))


def followed(s, first, then):
    return all(s.startswith(then, i + len(first)) for i in range(len(s)) if s.startswith(first, i))


def never_before(s, first, second):
    return not any(a == first and second in s[i + 1:] for i, a in enumerate(s))


def longest_run(s, symbol):
    return max((len(piece) for piece in "".join(c if c == symbol else " " for c in s).split()), default=0)


SENTENCES = [
    # runs and pairs
    ("strings with no more than two consecutive 0s", "01", "0", lambda s: "000" not in s),
    ("strings over {a,b} with at most two consecutive a's", "ab", "a", lambda s: "aaa" not in s),
    ("strings with a run of at least 3 zeros", "01", "0", lambda s: longest_run(s, "0") >= 3),
    ("strings with no run of at least 2 ones", "01", "1", lambda s: longest_run(s, "1") < 2),
    ("strings with no two 0s next to each other", "01", "0", lambda s: "00" not in s),
    ("strings over {a,b} with no two adjacent b's", "ab", "b", lambda s: "bb" not in s),
    ("contains at least one pair of consecutive 1s", "01", "1", lambda s: places(s, "11") >= 1),
    ("contains at most one pair of consecutive 1s", "01", "1", lambda s: places(s, "11") <= 1),
    ("strings with exactly two pairs of consecutive 0s", "01", "0", lambda s: places(s, "00") == 2),
    ("strings with at least two 0s not necessarily consecutive", "01", "0", lambda s: s.count("0") >= 2),
    # order
    ("every 0 is followed by 11", "01", "01", lambda s: followed(s, "0", "11")),
    ("binary strings in which every 00 is immediately followed by 1", "01", "01",
     lambda s: followed(s, "00", "1")),
    ("strings over {a,b} where each a is followed by a b", "ab", "ab", lambda s: followed(s, "a", "b")),
    ("strings over {a,b} where every ab is followed by ab", "ab", "ab", lambda s: followed(s, "ab", "ab")),
    ("every 1 is followed by 1 and ends with 0", "01", "01",
     lambda s: followed(s, "1", "1") and s.endswith("0")),
    ("strings where no 0 comes before a 1", "01", "01", lambda s: never_before(s, "0", "1")),
    ("strings where all 0s come before all 1s", "01", "01", lambda s: never_before(s, "1", "0")),
    ("strings over {a,b,c} where all a's precede all b's", "abc", "abc", lambda s: never_before(s, "b", "a")),
    ("strings over {a,b,c} in which no c appears before an a", "abc", "abc", lambda s: never_before(s, "c", "a")),
    # prefixes and suffixes
    ("strings containing 00 as a suffix", "01", "0", lambda s: s.endswith("00")),
    ("strings having 1 as prefix and 0 as suffix", "01", "01",
     lambda s: s.startswith("1") and s.endswith("0")),
    ("strings that do not contain 01 as a prefix", "01", "01", lambda s: not s.startswith("01")),
    ("starts with 0 but not with 00", "01", "0", lambda s: s.startswith("0") and not s.startswith("00")),
    ("strings that end with 1 but not with 11", "01", "1", lambda s: s.endswith("1") and not s.endswith("11")),
    # numbers
    ("binary numbers greater than 5", "01", "1", lambda s: value(s) > 5),
    ("binary numbers that are less than 6", "01", "1", lambda s: value(s) < 6),
    ("ternary numbers whose value is at least 7", "012", "12", lambda s: value(s, 3) >= 7),
    ("octal numbers with value at most 20", OCTAL, "12", lambda s: value(s, 8) <= 20),
    ("decimal numbers greater than 42", DECIMAL, "42", lambda s: int(s or "0") > 42),
    ("binary numbers that are powers of 2", "01", "1", lambda s: value(s) > 0 and value(s) & (value(s) - 1) == 0),
    ("even binary numbers without consecutive 1s", "01", "1", lambda s: value(s) % 2 == 0 and "11" not in s),
    ("odd binary numbers with at least two 0s", "01", "0", lambda s: value(s) % 2 == 1 and s.count("0") >= 2),
    ("number of 0s minus number of 1s is divisible by 3", "01", "01",
     lambda s: (s.count("0") - s.count("1")) % 3 == 0),
    ("strings over {a,b} where the number of a's minus the number of b's is a multiple of 4", "ab", "ab",
     lambda s: (s.count("a") - s.count("b")) % 4 == 0),
    ("binary strings where the sum of the digits is divisible by 3", "01", "1", lambda s: s.count("1") % 3 == 0),
    ("decimal strings whose digit sum is divisible by 9", DECIMAL, "9", lambda s: sum(map(int, s)) % 9 == 0),
    ("ternary strings in which the sum of digits leaves remainder 1 when divided by 4", "012", "12",
     lambda s: sum(map(int, s)) % 4 == 1),
    ("hexadecimal strings with an even digit sum", HEX, "1f",
     lambda s: sum(int(c, 16) for c in s) % 2 == 0),
    # several conditions
    ("contains 00 or 11 but not both", "01", "01", lambda s: ("00" in s) != ("11" in s)),
    ("contains either 00 or 11, but not both", "01", "01", lambda s: ("00" in s) != ("11" in s)),
    ("starts with 0 and has even length, or starts with 1 and has odd length", "01", "01",
     lambda s: (s[:1] == "0" and len(s) % 2 == 0) or (s[:1] == "1" and len(s) % 2 == 1)),
    ("strings over {a,b} that contain aa and end with b, or start with b and have even length", "ab", "ab",
     lambda s: ("aa" in s and s.endswith("b")) or (s.startswith("b") and len(s) % 2 == 0)),
    ("strings whose length is a multiple of 2 or 3", "01", "1", lambda s: len(s) % 2 == 0 or len(s) % 3 == 0),
    ("strings whose length is divisible by 2 and 3", "01", "1", lambda s: len(s) % 6 == 0),
    ("divisible by 2 or 3", "01", "1", lambda s: value(s) % 2 == 0 or value(s) % 3 == 0),
    ("number of 1s is divisible by 2 or 3", "01", "1",
     lambda s: s.count("1") % 2 == 0 or s.count("1") % 3 == 0),
    ("strings with length at least 2 whose second last symbol is 0", "01", "0",
     lambda s: len(s) >= 2 and s[-2] == "0"),
    ("strings with an equal number of 01 and 10", "01", "01", lambda s: places(s, "01") == places(s, "10")),
    ("strings over {a,b} with an equal number of ab and ba", "ab", "ab",
     lambda s: places(s, "ab") == places(s, "ba")),
]


@pytest.mark.parametrize("sentence,alphabet,symbols,meaning", SENTENCES, ids=[s[0] for s in SENTENCES])
def test_exercise_sentence_means_what_it_says(sentence, alphabet, symbols, meaning):
    spec = analyst.analyze(sentence)
    assert "".join(sorted(spec.alphabet)) == alphabet
    dfa = architect.design(spec)
    wrong = [w for w in words(alphabet, symbols) if run(dfa, w) != meaning(w)]
    assert wrong[:5] == []
    assert validator.validate(dfa, spec) == (True, "Passed")
    for word in words(alphabet, symbols)[:300]:
        assert explained(spec, word) == meaning(word), word
        assert validator.get_truth(word, spec) == meaning(word), word


NO_SINGLE_READING = [
    "strings with exactly two consecutive 0s",
    "any string except 11",
    "strings that end the way they begin",
    "does not end with 101 or 010",
    "strings that do not start with 01 or end with 10",
    "strings with more 1s than 0s",
    # a "not" in front of a rule about order
    "not every 0 is followed by 1",
    "every 0 is not followed by 1",
    "strings where not all 0s come before all 1s",
    "strings that do not have at most two consecutive 0s",
    "0 comes before 1",                                    # some 0, or every 0?
    "every 0 is eventually followed by 1",
    "every 0 is followed by 1 or more 1s",
    "all 0s come before all 0s",
    # numbers without a base, or about something else
    "strings over {a,b} where the sum of the digits is divisible by 3",
    "strings over {a,b} greater than 5",
    "strings greater than 5",
    "ternary numbers that are powers of 2",
    "binary numbers greater than 500",
    # grouping that the words do not settle
    "starts with 0 and has even length or starts with 1 and has odd length",
    "does not contain 00 and has even length, or contains 11 and has odd length",
    "contains 00 or 11 or 10 but not both",
    "does not contain 00 or 11 but not both",
    "strings over {a,b,c} with an equal number of ab and ba",
    "strings with an equal number of 01 and 11",
    "length is not divisible by 2 or 3",
    "number of 1s is divisible by 3 and 11",
    "strings over {a,b} with at most two consecutive 0s",
    "not numbers divisible by 3 without consecutive 1s",
]


@pytest.mark.parametrize("sentence", NO_SINGLE_READING)
def test_sentence_without_a_single_reading_is_refused(sentence):
    with pytest.raises(ValueError) as error:
        architect.design(analyst.analyze(sentence))
    assert 0 < len(str(error.value)) < 300
    assert "~" not in str(error.value)


# Found in review: the words that open or close one half were meant for both, so the
# sentence is refused rather than applying them to one half only.
SCOPE_OVER_BOTH_HALVES = [
    "binary strings of odd length that start with 0 and end with 0, or start with 1 and end with 1",
    "binary numbers divisible by 3 that start with 1 and end with 0, or end with 1 and contain 00",
    "strings of even length that start with 0 and end with 1, or start with 1 and end with 0",
    "non-empty strings that start with 0 and end with 1, or start with 1 and end with 0",
    "odd numbers that start with 1 and contain 00, or end with 1 and contain 11",
    "strings of length 4 that start with 0 and end with 1, or start with 1 and end with 0",
    "ternary strings that end with 1 and start with 2, or have remainder 1 when divided by 3 and contain 00",
    "has even length and has even number of 1s, or has odd number of 1s and ends with 1 except the empty string",
    # "next to each other" after two counts
    "at least two 0s or two 1s next to each other",
    "at least two 0s and two 1s next to each other",
    "at most two 0s or two 1s next to each other",
    "exactly two 0s or two 1s next to each other",
    "at least two a's or two b's side by side",
    "at least two 0s or at least two 1s next to each other",
    "at least 2 zeros and 2 ones next to each other",
    "at least two 0s or two 1s in a row",
    # the length or the pattern before "that" belongs to the subject
    "strings having length 3 that start with 0 and end with 1, or start with 1 and end with 0",
    "strings having length at least 4 that start with 0 and end with 1, or start with 1 and end with 0",
    "words having length 2 that contain 00 and end with 0, or contain 11 and end with 1",
    "strings having a length 3 whose first symbol is 0 and last symbol is 1, or start with 1 and end with 0",
    "strings containing 00 that start with 0 and end with 1, or start with 1 and end with 0",
    # other words between the two counts
    "at least two 0s or no more than two 1s next to each other",
    "at least two 0s or no less than two 1s next to each other",
    "at least two 0s or >= two 1s next to each other",
    "with two or more 0s or two 1s next to each other",
    "at least two 0s or also two 1s side by side",
    "at least two 0s and also two 1s side by side",
    "at least two occurrences of 0 or two 1s next to each other",
    "at least 10 0s or two 1s next to each other",
    "at least 12 0s or two 1s next to each other",
    "at least 11 0s and two 1s in a row",
    "exactly 0 0s or two 1s next to each other",
    # fragments
    "every run of at least 3 0s",
    "every block of at least two 0s",
    "has length 3 and has length 4, or contains 00 and ends with 1",
]


@pytest.mark.parametrize("sentence", SCOPE_OVER_BOTH_HALVES)
def test_a_sentence_found_to_be_guessed_is_refused(sentence):
    with pytest.raises(ValueError):
        analyst.analyze(sentence)


# Wordings that must keep the reading they already had.
STILL_READ = [
    ("binary strings that start with 0 and end with 0, or start with 1 and end with 1",
     lambda s: s != "" and s[0] == s[-1]),
    ("design a DFA that accepts strings which start with 0 and end with 1, or start with 1 and end with 0",
     lambda s: s != "" and s[0] != s[-1]),
    ("strings with even numbers of symbols", lambda s: len(s) % 2 == 0),
    ("strings with even numbers of bits", lambda s: len(s) % 2 == 0),
    ("strings with even numbers of 1", lambda s: s.count("1") % 2 == 0),
    ("odd numbers of 0", lambda s: s.count("0") % 2 == 1),
    ("equal number of '01' and '10'", lambda s: places(s, "01") == places(s, "10")),
    ("contains 00 or two 1s next to each other", lambda s: "00" in s or "11" in s),
    # each count has its own words, so nothing is shared
    ("contains two 0s in a row or two 1s in a row", lambda s: "00" in s or "11" in s),
    ("two 0s next to each other or two 1s next to each other", lambda s: "00" in s or "11" in s),
]


@pytest.mark.parametrize("sentence,meaning", STILL_READ, ids=[s for s, _ in STILL_READ])
def test_a_wording_keeps_its_reading(sentence, meaning):
    spec = analyst.analyze(sentence)
    dfa = architect.design(spec)
    assert [w for w in words("01", "01") if run(dfa, w) != meaning(w)][:5] == []
    assert validator.validate(dfa, spec) == (True, "Passed")


@pytest.mark.parametrize("modulus", [59, 100])
def test_a_ternary_digit_sum_with_a_large_divisor_is_still_checked(modulus):
    spec = analyst.analyze(f"ternary strings whose sum of digits is divisible by {modulus}")
    dfa = architect.design(spec)
    assert validator.validate(dfa, spec) == (True, "Passed")


def test_a_negated_value_bound_reads_as_english():
    from core.teaching.explain import explain

    spec = analyst.analyze("binary numbers not greater than 5")
    language = explain(spec, architect.design(spec))["language"]
    assert "do not (are" not in language


@pytest.mark.parametrize("sentence", [
    "binary numbers that are not exactly 5",
    "binary numbers divisible by 2 or divisible by 3 but not both",
    "binary numbers greater than 5 or divisible by 3 but not both",
])
def test_a_negated_pair_of_conditions_is_not_reworded_as_one(sentence):
    from core.teaching.explain import explain

    spec = analyst.analyze(sentence)
    language = explain(spec, architect.design(spec))["language"]
    assert "do not (" in language
    assert "are not," not in language
