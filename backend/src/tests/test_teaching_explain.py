"""Explanations: every sentence about a state, arrow or string is checked against plain Python."""
import itertools

import pytest

from core.architect import ArchitectAgent
from core.models import DFA, LogicSpec
from core.prompt_parser import parse_prompt
from core.teaching import explain as explain_module
from core.teaching.explain import Unexplained, explain
from core.teaching.meanings import describe, tracker_for
from tests.reference import run, words


def build(spec):
    return ArchitectAgent("none").design(spec)


def atom(logic_type, target=None, alphabet=("0", "1"), children=()):
    return LogicSpec(logic_type=logic_type, target=target, alphabet=list(alphabet), children=list(children))


# ---------------------------------------------------------------------------
# Each fact a tracker states is rebuilt here from the whole string, by looking at it
# ---------------------------------------------------------------------------

def q(text):
    return f'"{text}"' if text else "\u03b5"


def longest_start(word, pattern):
    """The longest beginning of pattern that word ends with."""
    return max((pattern[:k] for k in range(len(pattern) + 1) if word.endswith(pattern[:k])), key=len)


def contains_01(w):
    if "01" in w:
        return '"01" has appeared.'
    return 'No "01" yet, and the last symbol is "0".' if w.endswith("0") else \
        'No "01" yet, and the string read does not end with "0".'


def contains_1(w):
    return '"1" has appeared.' if "1" in w else 'No "1" yet.'


def contains_0110(w):
    if "0110" in w:
        return '"0110" has appeared.'
    x = longest_start(w, "0110")
    if not x:
        return 'No "0110" yet, and the string read does not end with "0", "01" or "011".'
    if x == "011":
        return 'No "0110" yet, and the string read ends with "011".'
    return f'No "0110" yet, and "{x}" is the longest beginning of "0110" that the string read ends with.'


def ends_01(w):
    if w.endswith("01"):
        return 'The string read ends with "01".'
    if w.endswith("0"):
        return 'The string read ends with "0" but not with "01".'
    return 'The string read does not end with "0" or "01".'


def ends_1(w):
    return 'The last symbol is "1".' if w.endswith("1") else 'The string read does not end with "1".'


def starts_10(w):
    if w.startswith("10"):
        return 'The string starts with "10".'
    if w == "":
        return "Nothing has been read yet."
    if w == "1":
        return 'The string read is exactly "1", the beginning of "10".'
    return 'The string does not start with "10", and reading more cannot change that.'


def n_of(number, symbol=None):
    name = "symbol" if symbol is None else f'"{symbol}"'
    return f"{number} {name}" + ("" if number == 1 else "s")


def exactly_up_to(cap, value, symbol, past):
    return f"Exactly {n_of(value, symbol)} read." if value < cap else past


def even(value, what):
    return f"An {'odd' if value % 2 else 'even'} number of {what} has been read."


def value_mod(k, base=2):
    named = {2: "binary", 3: "base-3", 10: "decimal"}[base]
    return lambda w: (f"Read as a {named} number, the string so far leaves remainder "
                      f"{(int(w, base) if w else 0) % k} when divided by {k}.")


ATOMS = [
    ("CONTAINS", "01", "01", contains_01, lambda w: "01" in w),
    ("NOT_CONTAINS", "1", "01", contains_1, lambda w: "1" not in w),
    ("CONTAINS", "0110", "01", contains_0110, lambda w: "0110" in w),
    ("NO_CONSECUTIVE", "1", "01",
     lambda w: '"11" has appeared.' if "11" in w else
     ('No "11" yet, and the last symbol is "1".' if w.endswith("1") else
      'No "11" yet, and the string read does not end with "1".'),
     lambda w: "11" not in w),
    ("ENDS_WITH", "01", "01", ends_01, lambda w: w.endswith("01")),
    ("NOT_ENDS_WITH", "1", "01", ends_1, lambda w: not w.endswith("1")),
    ("STARTS_WITH", "10", "01", starts_10, lambda w: w.startswith("10")),
    ("NOT_STARTS_WITH", "10", "01", starts_10, lambda w: not w.startswith("10")),
    ("EXACT_LENGTH", "2", "01", lambda w: exactly_up_to(3, len(w), None, "More than 2 symbols read."),
     lambda w: len(w) == 2),
    ("MIN_LENGTH", "3", "01", lambda w: exactly_up_to(3, len(w), None, "At least 3 symbols read."),
     lambda w: len(w) >= 3),
    ("MAX_LENGTH", "1", "01", lambda w: exactly_up_to(2, len(w), None, "More than 1 symbol read."),
     lambda w: len(w) <= 1),
    ("MIN_COUNT", "1:2", "01",
     lambda w: exactly_up_to(2, w.count("1"), "1", 'At least 2 "1"s read.'), lambda w: w.count("1") >= 2),
    ("MAX_COUNT", "0:1", "01",
     lambda w: exactly_up_to(2, w.count("0"), "0", 'More than 1 "0" read.'), lambda w: w.count("0") <= 1),
    ("LENGTH_MOD", "1:2", "01", lambda w: even(len(w), "symbols"), lambda w: len(w) % 2 == 1),
    ("LENGTH_MOD", "0:3", "01",
     lambda w: f"The number of symbols read leaves remainder {len(w) % 3} when divided by 3.",
     lambda w: len(w) % 3 == 0),
    ("COUNT_MOD", "a:1:3", "ab",
     lambda w: f"The number of \"a\"s read leaves remainder {w.count('a') % 3} when divided by 3.",
     lambda w: w.count("a") % 3 == 1),
    ("EVEN_COUNT", "1", "01", lambda w: even(w.count("1"), '"1"s'), lambda w: w.count("1") % 2 == 0),
    ("ODD_COUNT", "0", "01", lambda w: even(w.count("0"), '"0"s'), lambda w: w.count("0") % 2 == 1),
    ("DIVISIBLE_BY", "4", "01", value_mod(4), lambda w: int(w or "0", 2) % 4 == 0),
    ("NOT_DIVISIBLE_BY", "3", "012", value_mod(3, 3), lambda w: int(w or "0", 3) % 3 != 0),
    ("EVEN_NUMBER", None, "01", value_mod(2), lambda w: int(w or "0", 2) % 2 == 0),
    ("PRODUCT_EVEN", None, "12",
     lambda w: "An even digit has been read." if "2" in w else "No even digit has been read.",
     lambda w: "2" in w),
    ("PRODUCT_ODD", None, "12",
     lambda w: "An even digit has been read." if "2" in w else "No even digit has been read.",
     lambda w: "2" not in w),
]
IDS = [f"{a[0]}-{a[1]}" for a in ATOMS]


def check_explanation(spec, predicate, expected_fact=None, level="exam"):
    dfa = build(spec)
    result = explain(spec, dfa, level)
    states = {s["id"]: s for s in result["states"]}
    assert sorted(states) == sorted(dfa.states)
    assert result["states"][0]["id"] == dfa.start_state and result["states"][0]["start"]
    for entry in states.values():
        assert entry["accepting"] == (entry["id"] in dfa.accept_states)

    assert sorted((a["from"], a["symbol"]) for a in result["arrows"]) == \
        sorted(itertools.product(dfa.states, sorted(dfa.alphabet)))
    for arrow in result["arrows"]:
        assert dfa.transitions[arrow["from"]][arrow["symbol"]] == arrow["to"]
        assert arrow["reason"]

    for word in words(spec.alphabet, 7):
        state = dfa.start_state
        for symbol in word:
            state = dfa.transitions[state][symbol]
        entry = states[state]
        if expected_fact and entry["kind"] == "facts":
            assert expected_fact(word) in entry["meaning"], (word, entry["meaning"])
        if "Nothing read from here" in entry["meaning"]:
            assert not any(predicate(word + rest) for rest in words(spec.alphabet, 5))
        if "Every continuation from here" in entry["meaning"]:
            assert all(predicate(word + rest) for rest in words(spec.alphabet, 5))

    assert all(predicate(w) and run(dfa, w) for w in result["accepted_examples"])
    assert all(not predicate(w) and not run(dfa, w) for w in result["rejected_examples"])
    for walk in result["walks"]:
        assert predicate(walk["word"]) == walk["accepted"]
        assert walk["path"][0] == dfa.start_state and len(walk["path"]) == len(walk["word"]) + 1
        for before, symbol, after in zip(walk["path"], walk["word"], walk["path"][1:]):
            assert dfa.transitions[before][symbol] == after

    mistake = result["mistake"]
    if mistake:
        change = mistake["change"]
        assert dfa.transitions[change["from"]][change["symbol"]] == change["to"] != change["instead"]
        transitions = {s: dict(row) for s, row in dfa.transitions.items()}
        transitions[change["from"]][change["symbol"]] = change["instead"]
        changed = DFA(states=dfa.states, alphabet=dfa.alphabet, transitions=transitions,
                      start_state=dfa.start_state, accept_states=dfa.accept_states)
        assert run(changed, mistake["word"]) != predicate(mistake["word"])
        assert mistake["should_accept"] == predicate(mistake["word"])
    turn = result["your_turn"]
    assert turn["answer"] == dfa.transitions[turn["state"]][turn["symbol"]]
    for pair in result.get("why_needed") or []:
        first, second = (DFA(states=dfa.states, alphabet=dfa.alphabet, transitions=dfa.transitions,
                             start_state=s, accept_states=dfa.accept_states) for s in pair["states"])
        assert run(first, pair["word"]) != run(second, pair["word"])
    return result


@pytest.mark.parametrize("logic_type,target,alphabet,fact,predicate", ATOMS, ids=IDS)
def test_every_fact_is_true_of_the_string_it_is_about(logic_type, target, alphabet, fact, predicate):
    tracker = tracker_for(atom(logic_type, target, alphabet), list(alphabet))
    for word in words(alphabet, 8):
        state = tracker.start
        for symbol in word:
            state = tracker.step(state, symbol)
        assert tracker.facts(state) == (fact(word),), word
        assert tracker.accepts(state) == predicate(word), word


@pytest.mark.parametrize("logic_type,target,alphabet,fact,predicate", ATOMS, ids=IDS)
def test_explanation_of_every_kind_of_condition(logic_type, target, alphabet, fact, predicate):
    check_explanation(atom(logic_type, target, alphabet), predicate, fact)


@pytest.mark.parametrize("prompt,predicate", [
    ("even number of 1s and ends with 0", lambda w: w.count("1") % 2 == 0 and w.endswith("0")),
    ("starts with 1 or ends with 00", lambda w: w.startswith("1") or w.endswith("00")),
    ("length at least 2 and at most 4", lambda w: 2 <= len(w) <= 4),
    ("strings that do not have exactly two 1s", lambda w: w.count("1") != 2),
    ("strings that start and end with the same symbol", lambda w: w != "" and w[0] == w[-1]),
    ("contains 'ab' and even length over {a,b}", lambda w: "ab" in w and len(w) % 2 == 0),
])
def test_combined_conditions(prompt, predicate):
    check_explanation(parse_prompt(prompt), predicate)


def test_the_worked_example_of_explaining_md():
    spec = parse_prompt("contains 01")
    result = check_explanation(spec, lambda w: "01" in w, contains_01, level="beginner")
    assert result["language"] == 'Strings of 0s and 1s that contain "01".'
    assert [s["meaning"] for s in result["states"]] == [
        'No "01" yet, and the string read does not end with "0".',
        'No "01" yet, and the last symbol is "0".',
        '"01" has appeared. Every continuation from here is accepted.',
    ]
    assert result["mistake"]["word"] == "001" and result["mistake"]["change"]["instead"] == "q0"
    reasons = {(a["from"], a["symbol"]): a["reason"] for a in result["arrows"]}
    assert reasons[("q1", "1")] == 'This completes "01".'
    assert "argument" not in result and "why_needed" not in result


def test_exam_level_adds_the_argument_and_the_separating_strings():
    spec = parse_prompt("contains 01")
    result = explain(spec, build(spec), "exam")
    assert len(result["argument"]) == 5
    assert len(result["why_needed"]) == 3 and result["can_be_merged"] == []


def test_a_long_meaning_is_replaced_by_examples(monkeypatch):
    monkeypatch.setattr(explain_module, "MAX_MEANING", 100)
    spec = parse_prompt("strings that start and end with the same symbol")
    result = explain(spec, build(spec), "exam")
    replaced = [s for s in result["states"] if s["kind"] == "examples"]
    assert replaced and result["argument"] is None
    for state in replaced:
        assert state["meaning"].startswith("Reached by, for example, ")


def test_what_two_alternatives_share_is_said_once():
    spec = parse_prompt("even number of 1s and ends with 0")
    result = explain(spec, build(spec), "exam")
    assert 'An odd number of "1"s has been read.' in [s["meaning"] for s in result["states"]]
    assert result["argument"]


def test_no_argument_when_one_meaning_fits_two_states():
    spec = atom("CONTAINS", "1")
    doubled = DFA(states=["q0", "q1", "q2"], alphabet=["0", "1"], start_state="q0", accept_states=["q1", "q2"],
                  transitions={"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q2", "1": "q2"},
                               "q2": {"0": "q1", "1": "q1"}})
    result = explain(spec, doubled, "exam")
    assert result["argument"] is None and result["can_be_merged"] == [["q1", "q2"]]
    assert len({s["meaning"] for s in result["states"]}) == 3


def test_descriptions_read_as_sentences():
    assert describe(parse_prompt("does not contain 11")) == 'Strings of 0s and 1s that do not contain "11".'
    assert describe(parse_prompt("over {a,b}, ends with a or starts with b")) == \
        'Strings over {a, b} that end with "a" or start with "b".'
    assert describe(atom("NOT", children=[atom("LENGTH_MOD", "0:3")])) == \
        "Strings of 0s and 1s that do not (have a length that leaves remainder 0 when divided by 3)."
    assert describe(atom("DIVISIBLE_BY", "3")) == "Strings of 0s and 1s that are, read as binary numbers, divisible by 3."


def test_a_wrong_automaton_is_not_explained():
    spec = parse_prompt("contains 01")
    with pytest.raises(Unexplained):
        explain(spec, build(parse_prompt("ends with 01")))


def test_a_spec_proposed_by_a_model_is_not_explained():
    spec = parse_prompt("contains 01")
    dfa = build(spec)
    spec.unverified = True
    with pytest.raises(Unexplained):
        explain(spec, dfa)


def test_a_tracker_that_disagrees_gives_no_explanation(monkeypatch):
    spec = parse_prompt("contains 01")
    monkeypatch.setattr(explain_module, "tracker_for",
                        lambda _, alphabet: tracker_for(atom("ENDS_WITH", "01"), alphabet))
    with pytest.raises(Unexplained):
        explain(spec, build(spec))


def test_an_unreachable_state_is_said_to_be_so():
    spec = atom("MIN_LENGTH", "0")
    machine = DFA(states=["q0", "q1"], alphabet=["0", "1"], start_state="q0", accept_states=["q0"],
                  transitions={"q0": {"0": "q0", "1": "q0"}, "q1": {"0": "q0", "1": "q1"}})
    result = explain(spec, machine)
    assert result["states"][1]["meaning"] == "No string reaches this state."
    assert result["arrows"][-1]["reason"] == "No string reaches the state this arrow leaves."


def test_missing_arrows_are_not_explained():
    spec = atom("EXACT_LENGTH", "0")
    partial = DFA(states=["q0"], alphabet=["0", "1"], transitions={"q0": {}}, start_state="q0",
                  accept_states=["q0"])
    with pytest.raises(Unexplained):
        explain(spec, partial)


def test_size_limits_and_levels():
    spec = atom("EXACT_LENGTH", "40")
    with pytest.raises(Unexplained, match="too large"):
        explain(spec, build(spec))
    with pytest.raises(Unexplained):
        explain(parse_prompt("contains 1"), build(parse_prompt("contains 1")), "expert")


def test_a_kind_without_a_tracker_is_refused():
    with pytest.raises(ValueError):
        tracker_for(atom("UNKNOWN"), ["0", "1"])
    with pytest.raises(ValueError):
        describe(atom("UNKNOWN"))


@pytest.mark.parametrize("prompt", ["ends with 01 or divisible by 2", "contains 0110 or even number of 1s"])
def test_an_arrow_reason_is_a_sentence_even_when_the_meaning_is_only_examples(prompt, monkeypatch):
    monkeypatch.setattr(explain_module, "MAX_MEANING", 100)
    spec = parse_prompt(prompt)
    result = explain(spec, build(spec))
    by_examples = {s["id"] for s in result["states"] if s["kind"] == "examples"}
    assert by_examples
    for arrow in result["arrows"]:
        assert "Now: Reached by" not in arrow["reason"] and "Reached by" not in arrow["reason"]
        if arrow["to"] in by_examples and arrow["from"] != arrow["to"]:
            assert arrow["reason"].startswith(f"There is no short description of {arrow['to']}; ")
            assert "strings that reach it include" in arrow["reason"]


@pytest.mark.parametrize("prompt,expected", [
    ("exactly 3 a's", ['Exactly 3 "a"s read.', 'More than 3 "a"s read.']),
    ("length at least 2 and at most 4", ["Exactly 2 symbols read.", "More than 4 symbols read."]),
])
def test_two_bounds_on_one_count_are_said_once(prompt, expected):
    spec = parse_prompt(prompt)
    result = explain(spec, build(spec), "exam")
    meanings = [s["meaning"].replace(" Nothing read from here can make the string accepted.", "")
                for s in result["states"]]
    assert set(expected) <= set(meanings)
    assert all(meaning.count(" read.") == 1 for meaning in meanings), meanings
    assert result["remember"].count("counting no further than") == 1
    assert result["argument"]
