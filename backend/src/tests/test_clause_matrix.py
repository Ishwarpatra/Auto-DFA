"""
Every kind of first clause, followed by every shape of second clause, joined by
and / or / but and their negations.

A prompt may be refused. One that is answered must match a predicate written
here. A follow-on that leaves words out has a predicate only for the first
clauses after which it can be read one way; after any other it must be refused.
"""
import itertools

import pytest

from core.analyst import AnalystAgent
from core.validator import DeterministicValidator

validator = DeterministicValidator()
analyst = AnalystAgent(model_name="test")

WORDS = ["".join(t) for n in range(8) for t in itertools.product("01", repeat=n)]


def value(s):
    return int(s, 2) if s else 0


def count(symbol, test):
    return lambda s: test(s.count(symbol))


# name -> (first clause, its predicate)
FIRSTS = {
    "length_exact": ("strings of length 3", lambda s: len(s) == 3),
    "length_min": ("length is at least 2", lambda s: len(s) >= 2),
    "length_unit": ("strings with at least 2 characters", lambda s: len(s) >= 2),
    "length_mod": ("length is divisible by 2", lambda s: len(s) % 2 == 0),
    "length_parity": ("strings of even length", lambda s: len(s) % 2 == 0),
    "count_listed": ("strings with at least two 1s", count("1", lambda n: n >= 2)),
    "count_named": ("number of 1s is at least 2", count("1", lambda n: n >= 2)),
    "parity_adjective": ("strings with an even number of 1s", count("1", lambda n: n % 2 == 0)),
    "parity_named": ("number of 1s is even", count("1", lambda n: n % 2 == 0)),
    "count_mod": ("number of 1s is divisible by 3", count("1", lambda n: n % 3 == 0)),
    "product": ("strings whose product is even", lambda s: "0" in s),
    "starts": ("strings that start with 1", lambda s: s.startswith("1")),
    "ends": ("strings that end with 1", lambda s: s.endswith("1")),
    "contains": ("strings that contain 00", lambda s: "00" in s),
    "not_contains": ("strings that do not contain 00", lambda s: "00" not in s),
    "consecutive": ("strings with two consecutive 1s", lambda s: "11" in s),
    "value_mod": ("numbers divisible by 3", lambda s: value(s) % 3 == 0),
    "value_parity": ("even numbers", lambda s: value(s) % 2 == 0),
    "same_ends": ("strings that start and end with the same symbol", lambda s: s != "" and s[0] == s[-1]),
}

# Second clauses that say what they are about: one predicate after any first.
FULL = {
    "length is divisible by 3": lambda s: len(s) % 3 == 0,
    "the length is a multiple of 3": lambda s: len(s) % 3 == 0,
    "length is at most 4": lambda s: len(s) <= 4,
    "of odd length": lambda s: len(s) % 2 == 1,
    "has at least 3 characters": lambda s: len(s) >= 3,
    "number of 0s is even": count("0", lambda n: n % 2 == 0),
    "number of 0s is divisible by 3": count("0", lambda n: n % 3 == 0),
    "number of 0s is at least 2": count("0", lambda n: n >= 2),
    "has an even number of 0s": count("0", lambda n: n % 2 == 0),
    "has at least two 0s": count("0", lambda n: n >= 2),
    "with at least two 0s": count("0", lambda n: n >= 2),
    "an even number of 0s": count("0", lambda n: n % 2 == 0),
    "at least two 0s": count("0", lambda n: n >= 2),
    "two consecutive 0s": lambda s: "00" in s,
    "contains two consecutive 0s": lambda s: "00" in s,
    "starts with 0": lambda s: s.startswith("0"),
    "ends with 11": lambda s: s.endswith("11"),
    "contains 11": lambda s: "11" in s,
    "has 10": lambda s: "10" in s,
    "the value is divisible by 3": lambda s: value(s) % 3 == 0,
    "the binary value is divisible by 4": lambda s: value(s) % 4 == 0,
}

NUMERIC_VALUE_FIRSTS = ["starts", "ends", "contains", "not_contains", "consecutive", "value_mod", "value_parity",
                        "same_ends"]


def by_value(k):
    """A bare "divisible by k" is the number only if no length or count came before."""
    return {name: (lambda s: value(s) % k == 0) for name in NUMERIC_VALUE_FIRSTS}


def carried(joiner, pattern):
    """A bare pattern repeats the verb of the clause before it."""
    readings = {"contains": lambda s: pattern in s}
    negated = joiner.endswith("not")
    # after "starts with 1", "not 11" narrows it; "not 00" adds nothing, so it was not meant
    if not negated or pattern.startswith("1"):
        readings["starts"] = lambda s: s.startswith(pattern)
    if not negated or pattern.endswith("1"):
        readings["ends"] = lambda s: s.endswith(pattern)
    if not negated:
        readings["not_contains"] = None
    return readings


# Second clauses with words left out: {first clause: predicate}; other firsts must refuse.
def bare_shapes(joiner):
    negated = joiner.endswith("not")
    shapes = {
        "divisible by 3": by_value(3),
        "is divisible by 3": by_value(3),
        "are divisible by 3": by_value(3),
        "a multiple of 3": by_value(3),
        "is a multiple of 3": by_value(3),
        "it is divisible by 3": by_value(3),
        "even": {}, "odd": {}, "is even": {}, "is odd": {}, "4": {}, "equal to 3": {},
        "at most 4": {}, "at most 1": {}, "1s": {}, "two 0s": {}, "3 0s": {},
    }
    if joiner in ("and", "or"):
        # "divisible by 2 and 4" says "divisible by" twice, about the same quantity
        shapes["4"] = {"length_mod": lambda s: len(s) % 4 == 0, "count_mod": count("1", lambda n: n % 4 == 0),
                       "value_mod": lambda s: value(s) % 4 == 0}
    for pattern in ("11", "01", "10"):
        shapes[pattern] = {k: v for k, v in carried(joiner, pattern).items() if v}
    if not negated:
        for name in ("length_min", "length_unit"):
            shapes["at most 4"][name] = lambda s: len(s) <= 4
        shapes["at most 4"]["count_named"] = count("1", lambda n: n <= 4)
        shapes["at most 1"] = {"length_min": lambda s: len(s) <= 1, "length_unit": lambda s: len(s) <= 1,
                               "count_named": count("1", lambda n: n <= 1)}
        if not joiner.startswith("or"):
            shapes["at most 4"]["count_listed"] = count("1", lambda n: n <= 4)
        shapes["two 0s"]["count_listed"] = count("0", lambda n: n >= 2)
        shapes["3 0s"]["count_listed"] = count("0", lambda n: n >= 3)
        if not joiner.startswith("or"):
            shapes["1s"]["parity_adjective"] = count("1", lambda n: n % 2 == 0)
    return shapes


JOINERS = ["and", "or", "but", "and not", "or not", "but not"]


def wrong_word(spec, predicate):
    for word in WORDS:
        if validator.get_truth(word, spec) != predicate(word):
            return word
    return None


def run(cases):
    """cases: (prompt, predicate or None). Returns the wrong ones and the answered ones."""
    wrong, answered = [], []
    for prompt, predicate in cases:
        try:
            spec = analyst.analyze(prompt)
        except ValueError as error:
            assert 0 < len(str(error)) < 300, prompt
            continue
        answered.append(prompt)
        if predicate is None:
            wrong.append((prompt, "must be refused"))
        elif wrong_word(spec, predicate) is not None:
            wrong.append((prompt, wrong_word(spec, predicate)))
    return wrong, answered


def second_of(verb, pattern):
    if verb == "starts":
        return lambda s: s.startswith(pattern)
    return lambda s: s.endswith(pattern)


def join(joiner, first, second):
    a_or = joiner.startswith("or")
    if joiner.endswith("not"):
        return lambda s: (first(s) or not second(s)) if a_or else (first(s) and not second(s))
    return lambda s: (first(s) or second(s)) if a_or else (first(s) and second(s))


@pytest.mark.parametrize("name", FIRSTS)
def test_a_full_second_clause(name):
    text, first = FIRSTS[name]
    cases = [(f"{text} {joiner} {follow}", join(joiner, first, second))
             for joiner, (follow, second) in itertools.product(JOINERS, FULL.items())]
    wrong, _ = run(cases)
    assert wrong == []


@pytest.mark.parametrize("name", FIRSTS)
def test_a_second_clause_with_words_left_out(name):
    text, first = FIRSTS[name]
    cases = []
    for joiner in JOINERS:
        for follow, readings in bare_shapes(joiner).items():
            second = readings.get(name)
            expected = second and join(joiner, first, second)
            # "do not contain 00 or 11" is read as neither one, as exam English means it
            if name == "not_contains" and joiner == "or" and follow.isdigit():
                expected = lambda s, p=follow: "00" not in s and p not in s
            cases.append((f"{text} {joiner} {follow}", expected))
        for pattern in ("11", "01"):
            # "with X" repeats "starts"/"ends", and means "contains" after "contains"
            second = {"contains": lambda s, p=pattern: p in s}
            if joiner == "or":
                second["starts"] = lambda s, p=pattern: s.startswith(p)
                second["ends"] = lambda s, p=pattern: s.endswith(p)
            found = second.get(name)
            if joiner.endswith("not") and name != "contains":
                found = None
                # "starts with 1 but not with 11": a longer beginning of the same kind is left out
                longer = pattern.startswith("1") if name == "starts" else pattern.endswith("1")
                if joiner in ("and not", "but not") and name in ("starts", "ends") and longer:
                    found = second_of(name, pattern)
            # after any other first clause "with 11" can only mean containing it
            if found is None and name not in ("starts", "ends", "contains"):
                found = lambda s, p=pattern: p in s
            cases.append((f"{text} {joiner} with {pattern}", found and join(joiner, first, found)))
    wrong, _ = run(cases)
    assert wrong == []


def test_the_matrix_is_not_passed_by_refusing_everything():
    wanted = []
    for name, (text, first) in FIRSTS.items():
        for follow in ["number of 0s is at least 2", "length is at most 4", "contains 11", "has an even number of 0s",
                       "the value is divisible by 3"]:
            wanted.append((f"{text} or {follow}", join("or", first, FULL[follow])))
    for name in NUMERIC_VALUE_FIRSTS:
        wanted.append((f"{FIRSTS[name][0]} or divisible by 3",
                       join("or", FIRSTS[name][1], by_value(3)[name])))
    for joiner in JOINERS:
        for follow, readings in bare_shapes(joiner).items():
            for name, second in readings.items():
                if follow in ("11", "are divisible by 3", "at most 4", "two 0s", "1s"):
                    wanted.append((f"{FIRSTS[name][0]} {joiner} {follow}", join(joiner, FIRSTS[name][1], second)))
    wrong, answered = run(wanted)
    assert wrong == []
    # the rest are refused as contradictions, double endings or unclear negations
    assert len(answered) > 0.75 * len(wanted), sorted(set(p for p, _ in wanted) - set(answered))


QUOTED = [
    "length is divisible by 2 or divisible by 3",
    "number of 0s is divisible by 2 and not divisible by 3",
    "number of 1s is even or divisible by 3",
    "length is even and divisible by 3",
    "strings whose length is divisible by 4 but is not divisible by 8",
    "length is a multiple of 2 or a multiple of 3",
    "the length of the string is divisible by 2 or is a multiple of 3",
    "number of 1s is at least 2 and the number is even",
    "starts with 1 or at least two 0s",
    "ends with 1 or with an even number of 0s",
    "language consisting of at least two a's",
    "the set of at least two a's",
]


@pytest.mark.parametrize("prompt", QUOTED)
def test_reviewed_prompts_are_refused(prompt):
    with pytest.raises(ValueError):
        analyst.analyze(prompt)


@pytest.mark.parametrize("prompt,predicate", [
    # the same string under another name
    ("strings that start with 0 and the string ends with 1", lambda s: s.startswith("0") and s.endswith("1")),
    ("the string starts with 0 and the string ends with 1", lambda s: s.startswith("0") and s.endswith("1")),
    ("starts with 0 and every string has even length", lambda s: s.startswith("0") and len(s) % 2 == 0),
    ("strings that start with 1 and the input ends with 0", lambda s: s.startswith("1") and s.endswith("0")),
    ("strings that do not start with 0 and the string ends with 1",
     lambda s: not s.startswith("0") and s.endswith("1")),
    # classroom wordings
    ("contains 00 as a substring", lambda s: "00" in s),
    ("strings with 00 as a substring", lambda s: "00" in s),
    ("strings having '101' as a substring", lambda s: "101" in s),
    ("does not contain 00 as a substring", lambda s: "00" not in s),
    ("strings without 00 as a substring", lambda s: "00" not in s),
    ("strings with no 00 as a substring", lambda s: "00" not in s),
    ("starts with 1 and has 00 as a substring", lambda s: s.startswith("1") and "00" in s),
    # "or strings ..." starts a second description, so nothing has to be repeated
    ("strings that start with 1 or strings with at least two 0s",
     lambda s: s.startswith("1") or s.count("0") >= 2),
    ("number of 1s is 2 or more", count("1", lambda n: n >= 2)),
    ("number of 0s is 2 or less", count("0", lambda n: n <= 2)),
    ("number of 1s is 2 or more and length is 3 or less",
     lambda s: s.count("1") >= 2 and len(s) <= 3),
])
def test_wordings_that_must_be_answered(prompt, predicate):
    assert wrong_word(analyst.analyze(prompt), predicate) is None


@pytest.mark.parametrize("prompt", [
    "over {a,b,0,1}, strings with at least one digit",
    "over {a,b,0,1}, strings with at least one letter",
    "over {a,b,0,1}, strings with exactly one digit",
    "strings over {a,b,0,1} containing at least two letters",
    "over {a,b,0,1}, even number of digits",
    "over {a,b,0,1}, starts and ends with the same letter",
    "strings with at least one letter",
    "over {a,b}, at least 2 digits",
    "over {0,1,2}, at least 2 bits",
])
def test_a_kind_of_symbol_that_is_not_the_whole_alphabet_is_refused(prompt):
    with pytest.raises(ValueError):
        analyst.analyze(prompt)


@pytest.mark.parametrize("prompt,shortest", [
    ("strings with at least 3 digits", 3), ("over {a,b}, at least 2 letters", 2), ("at least 2 bits", 2),
    ("over {a,b,0,1}, at least 2 symbols", 2), ("over {a,b,0,1}, at least 2 characters", 2),
])
def test_a_unit_that_covers_the_alphabet_means_length(prompt, shortest):
    spec = analyst.analyze(prompt)
    assert (spec.logic_type, spec.target) == ("MIN_LENGTH", str(shortest))


@pytest.mark.parametrize("prompt", [
    # "as a substring" contradicts "starts" and "ends", so neither reading is taken
    "strings that start with 00 as a substring",
    "strings ending with '01' as a substring",
])
def test_a_beginning_or_ending_as_a_substring_is_refused(prompt):
    with pytest.raises(ValueError):
        analyst.analyze(prompt)


@pytest.mark.parametrize("prompt", [
    # "any" alone does not start a second description
    "strings that start with 1 or any two consecutive 0s",
    # "it" and "the number" may mean the count that was just named
    "number of 1s is at least 2 and it is divisible by 3",
    "number of 1s is at least 2 or the number is even",
])
def test_an_unnamed_subject_is_refused(prompt):
    with pytest.raises(ValueError):
        analyst.analyze(prompt)


ZEROS_EVEN = count("0", lambda n: n % 2 == 0)


@pytest.mark.parametrize("prompt", [
    # "not with" after a beginning or ending may only mean "does not end with 00"
    "ends with 0 but not with two consecutive 0s",
    "ends with 0 and not with two consecutive 0s",
    "starts with 1 but not with three consecutive 1s",
    "starts with 1 but not with consecutive 1s",
    "strings that end with 1 but never with two 1s in a row",
    "strings that start and end with 0 but not with two consecutive 0s",
    "ends with 0 but not with at least two 0s",
    "ends with 0 and not with at most two 0s",
    "ends with 0 but not with exactly two 0s",
    "starts with 1 but not with more than one 1",
    "ends with 0 but not with an even number of 0s",
    "starts with 1 but never with two or more 1s",
    "strings that start and end with 0 but not with at least two 0s",
    # a run, unlike a parity or a bound, can be a beginning or an ending
    "starts with 1 and two consecutive 0s",
    "starts with 1 and at least two consecutive 0s",
    "starts with 1 or an even number of 0s",
    "ends with 0 and not at least two 0s",
    # "those with" may repeat "starts with" or mean containing
    "starts with 1 or those with 00",
    "strings that start with 1 or all with 00",
    "strings that end with 1 or any with 00",
    "starts with 1 or those with at least two 0s",
    # the bound could belong to either quantity
    "length at least 4 and at least two 1s and at most 5",
    "at least two a's and two b's and at most three",
    "strings with at least two 0s or at most three",
])
def test_fourth_review_prompts_are_refused(prompt):
    with pytest.raises(ValueError):
        analyst.analyze(prompt)


@pytest.mark.parametrize("prompt,predicate", [
    ("starts with 1 and with no consecutive 1s", lambda s: s.startswith("1") and "11" not in s),
    ("ends with 0 but with no two consecutive 0s", lambda s: s.endswith("0") and "00" not in s),
    ("ends with 0 but without two consecutive 0s", lambda s: s.endswith("0") and "00" not in s),
    ("ends with 0 but does not have at least two 0s", lambda s: s.endswith("0") and s.count("0") < 2),
    ("starts with 1 but does not contain two consecutive 0s", lambda s: s.startswith("1") and "00" not in s),
    ("starts with 1 and an even number of 0s", lambda s: s.startswith("1") and ZEROS_EVEN(s)),
    ("strings ending with 1 and an even number of 0s", lambda s: s.endswith("1") and ZEROS_EVEN(s)),
    ("starts with 1 and an odd number of 0s", lambda s: s.startswith("1") and s.count("0") % 2 == 1),
    ("strings that start and end with 1 and an even number of 0s",
     lambda s: s.startswith("1") and s.endswith("1") and ZEROS_EVEN(s)),
    ("starts with 1 and at least two 0s", lambda s: s.startswith("1") and s.count("0") >= 2),
    ("ends with 0 but at most two 1s", lambda s: s.endswith("0") and s.count("1") <= 2),
    ("strings with at least two 0s and at most three", lambda s: 2 <= s.count("0") <= 3),
    ("strings with at least 2 1s and at most 4", lambda s: 2 <= s.count("1") <= 4),
    ("starts with 1 and at least two 0s and at most three",
     lambda s: s.startswith("1") and 2 <= s.count("0") <= 3),
    ("set of all multiples of 3", lambda s: value(s) % 3 == 0),
    ("the set of multiples of 3", lambda s: value(s) % 3 == 0),
    ("DFA for the language of binary multiples of 3", lambda s: value(s) % 3 == 0),
])
def test_fourth_review_wordings_are_answered(prompt, predicate):
    assert wrong_word(analyst.analyze(prompt), predicate) is None


AB_WORDS = ["".join(t) for n in range(8) for t in itertools.product("ab", repeat=n)]


@pytest.mark.parametrize("prompt,predicate", [
    ("starts with a and at least one b", lambda s: s.startswith("a") and "b" in s),
    ("at least 2 a's and at most 3", lambda s: 2 <= s.count("a") <= 3),
    ("at least two a's but not more than four", lambda s: 2 <= s.count("a") <= 4),
    ("at most 3 a's and at least 1", lambda s: 1 <= s.count("a") <= 3),
])
def test_fourth_review_wordings_over_a_and_b(prompt, predicate):
    spec = analyst.analyze(prompt)
    assert sorted(spec.alphabet) == ["a", "b"]
    assert [w for w in AB_WORDS if validator.get_truth(w, spec) != predicate(w)] == []
