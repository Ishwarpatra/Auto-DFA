"""
The way textbooks and question papers word a language.

Each sentence is checked against a yes/no rule written in plain Python, which
shares nothing with the app. The sentences are written for this test: they have
the shapes found in question papers without quoting any.
"""
import pytest

from core.limits import PromptError
from tests.test_counting_and_wording import build, check


def first_alike_last_unlike(k, least):
    return lambda w: len(w) >= least and len(set(w[:k])) == 1 and w[-1] != w[0]


SENTENCES = [
    # openings
    ("design a DFA which accepts a binary string iff it starts with 0 and ends with 1", "01",
     lambda w: w.startswith("0") and w.endswith("1")),
    ("accepts a binary string if and only if every 11 in it is followed immediately by 0", "01",
     lambda w: all(w[i + 2:i + 3] == "0" for i in range(len(w)) if w[i:i + 2] == "11")),
    ("the set of all strings w over {a,b} such that w ends with ab", "ab", lambda w: w.endswith("ab")),
    # number values
    ("binary numbers whose integer value is divisible by 7", "01", lambda w: int(w or "0", 2) % 7 == 0),
    ("strings over {0,1} such that its decimal equivalent is not divisible by 5", "01",
     lambda w: int(w or "0", 2) % 5 != 0),
    ("strings of binary digits whose decimal value is a multiple of three", "01",
     lambda w: int(w or "0", 2) % 3 == 0),
    ("binary representation of numbers divisible by 3 but not divisible by 2", "01",
     lambda w: int(w or "0", 2) % 3 == 0 and int(w or "0", 2) % 2 != 0),
    ("set of all nonnegative integers divisible by 8 (input symbols are 0,1,2,3,4,5,6,7,8,9)", "0123456789",
     lambda w: int(w or "0") % 8 == 0),
    ("all strings over {0,1,2} whose sum of symbols (as numbers) is a multiple of five", "012",
     lambda w: sum(map(int, w)) % 5 == 0),
    # neither, nor
    ("set of all strings neither containing 00 nor 11", "01", lambda w: "00" not in w and "11" not in w),
    ("all strings over {a,b} that contain neither ab nor bb as a substring", "ab",
     lambda w: "ab" not in w and "bb" not in w),
    ("all the strings which neither contains bb nor ends with ba over {a,b}", "ab",
     lambda w: "bb" not in w and not w.endswith("ba")),
    ("all binary strings that contain 11 or 000 as a substring", "01", lambda w: "11" in w or "000" in w),
    # positions
    ("all strings that contain 1 in third position and 0 in second position from the end of the string", "01",
     lambda w: len(w) >= 3 and w[2] == "1" and w[-2] == "0"),
    ("strings over {a,b} of length at least five with a in the third position and b in the fifth position", "ab",
     lambda w: len(w) >= 5 and w[2] == "a" and w[4] == "b"),
    ("all strings of length at least five with a in the second position and b in the fourth position", "ab",
     lambda w: len(w) >= 5 and w[1] == "a" and w[3] == "b"),
    ("strings over {a,b} in which 3rd symbol from right hand side is a", "ab",
     lambda w: len(w) >= 3 and w[-3] == "a"),
    ("all binary strings with length at least 3, starting with the symbol 0 and having the symbol 1 "
     "in the second position", "01", lambda w: len(w) >= 3 and w[0] == "0" and w[1] == "1"),
    # order and neighbours
    ("alternating sequence of a's and b's", "ab", lambda w: "aa" not in w and "bb" not in w),
    ("strings over {0,1} in which each 1 is immediately preceded and followed by 0", "01",
     lambda w: all(0 < i < len(w) - 1 and w[i - 1] == w[i + 1] == "0" for i in range(len(w)) if w[i] == "1")),
    ("strings over {0,1} in which every 1 is immediately preceded by a 0", "01",
     lambda w: all(i > 0 and w[i - 1] == "0" for i in range(len(w)) if w[i] == "1")),
    ("strings of length three or more over {a,b} in which all b's precede the a's", "ab",
     lambda w: len(w) >= 3 and "ab" not in w),
    ("all the strings w over {0,1,2} such that the digits in w appear in non-decreasing order", "012",
     lambda w: list(w) == sorted(w)),
    # lengths
    ("strings over {a} of length 3i+4j for any non-negative values of i and j", "a",
     lambda w: any((len(w) - 3 * i) % 4 == 0 for i in range(len(w) // 3 + 1))),
    # counts and alphabets
    ("all strings containing odd number of 1's over alphabet set {0,1,2}", "012", lambda w: w.count("1") % 2 == 1),
    ("all strings over {a,b} having exactly one pair of two consecutive b's", "ab",
     lambda w: sum(w.startswith("bb", i) for i in range(len(w))) == 1),
    ("the language of all binary strings that starts with ab and ends with a", "ab",
     lambda w: w.startswith("ab") and w.endswith("a")),
    ("all binary strings that starts with bba", "ab", lambda w: w.startswith("bba")),
    # the first few alike, the last unlike them
    ("all the strings of length three or greater in which the leftmost two symbols are the same, "
     "but different from the rightmost symbol", "01", first_alike_last_unlike(2, 3)),
    ("strings over {a,b,c} of length at least 4 where the first three letters are the same and different "
     "from the last letter", "abc", first_alike_last_unlike(3, 4)),
]


@pytest.mark.parametrize("prompt,alphabet,predicate", SENTENCES, ids=[s[0][:60] for s in SENTENCES])
def test_sentence(prompt, alphabet, predicate):
    check(prompt, alphabet, predicate, {1: 40, 2: 10, 3: 7, 10: 3}[len(alphabet)])


@pytest.mark.parametrize("prompt", [
    "accepts a binary string only if it ends with 1",           # says what is needed, not what is enough
    "does not accept a binary string if it ends with 1",
    "positive integers divisible by 4",                         # zero is left out, which is not supported
    "binary strings that start with c",                         # "binary" does not say which third symbol
    "binary strings that contain a1",
    "binary numbers that start with a",
    "binary numbers whose integer value is prime",
    "all strings that contain neither aa nor bb and end with a or b",
    "strings where the first two symbols are the same as the rightmost symbol or not",
    "all strings starting and ending with different letters and digits",
])
def test_what_cannot_be_read_is_refused(prompt):
    with pytest.raises(PromptError):
        build(prompt)
