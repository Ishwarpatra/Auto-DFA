"""NFA and epsilon-NFA: running a word, and subset construction step by step."""
import json
import time

import pytest

from core.machines import NFA, ConversionError, MachineError, find_run, simulate, subset_construction
from core.machines.limits import check_same
from tests.reference import run, words
from tests.reference_machines import nfa_accepts, random_nfa, same_language

# Strings that end in 01 (Hopcroft, Motwani, Ullman, figure 2.9).
ENDS_01 = {
    "states": ["q0", "q1", "q2"], "alphabet": ["0", "1"], "start_state": "q0", "accept_states": ["q2"],
    "transitions": {"q0": {"0": ["q0", "q1"], "1": ["q0"]}, "q1": {"1": ["q2"]}},
}
# a*b*, with one epsilon move.
A_STAR_B_STAR = {
    "states": ["q0", "q1"], "alphabet": ["a", "b"], "start_state": "q0", "accept_states": ["q1"],
    "transitions": {"q0": {"a": ["q0"], "": ["q1"]}, "q1": {"b": ["q1"]}},
}


def table(result):
    """{(DFA state, symbol): DFA state}, read from the DFA of a subset construction."""
    return {(s, a): t for s, row in result["dfa"].transitions.items() for a, t in row.items()}


def test_subset_construction_matches_the_textbook_table():
    result = subset_construction(NFA(**ENDS_01))
    assert result["subsets"] == {"A": ["q0"], "B": ["q0", "q1"], "C": ["q0", "q2"]}
    assert table(result) == {
        ("A", "0"): "B", ("A", "1"): "A",
        ("B", "0"): "B", ("B", "1"): "C",
        ("C", "0"): "B", ("C", "1"): "A",
    }
    assert result["dfa"].start_state == "A" and result["dfa"].accept_states == ["C"]
    assert result["checked"] == {"max_length": 6, "words": 127}


def test_epsilon_closure_and_the_dead_state_are_shown_in_the_steps():
    result = subset_construction(NFA(**A_STAR_B_STAR))
    assert result["subsets"] == {"A": ["q0", "q1"], "B": ["q1"], "C": []}
    assert result["dfa"].start_state == "A" and result["dfa"].accept_states == ["A", "B"]
    assert result["steps"] == [
        {"from": "A", "symbol": "a", "move": ["q0"], "closure": ["q0", "q1"], "to": "A", "new": False},
        {"from": "A", "symbol": "b", "move": ["q1"], "closure": ["q1"], "to": "B", "new": True},
        {"from": "B", "symbol": "a", "move": [], "closure": [], "to": "C", "new": True},
        {"from": "B", "symbol": "b", "move": ["q1"], "closure": ["q1"], "to": "B", "new": False},
        {"from": "C", "symbol": "a", "move": [], "closure": [], "to": "C", "new": False},
        {"from": "C", "symbol": "b", "move": [], "closure": [], "to": "C", "new": False},
    ]


@pytest.mark.parametrize("first", range(0, 3000, 500))
def test_random_nfas_and_their_dfas_agree_on_every_length(first):
    for seed in range(first, first + 500):
        machine = random_nfa(seed)
        dfa = subset_construction(NFA(**machine))["dfa"]
        assert same_language(machine, dfa), f"seed {seed}"


def test_running_an_nfa_agrees_with_the_reference():
    for seed in range(300):
        machine = random_nfa(seed)
        nfa = NFA(**machine)
        dfa = subset_construction(nfa)["dfa"]
        for word in words(machine["alphabet"], 5):
            expected = nfa_accepts(machine, word)
            assert nfa.accepts(word) is expected, f"seed {seed}, word {word!r}"
            assert run(dfa, word) is expected, f"seed {seed}, word {word!r}"


def test_an_accepted_run_gives_a_path_that_follows_the_arrows():
    for seed in range(300):
        machine = random_nfa(seed)
        nfa = NFA(**machine)
        for word in words(machine["alphabet"], 4):
            result = nfa.run(word)
            assert len(result["active"]) == len(word) + 1
            assert (result["outcome"] == "accepted") == nfa_accepts(machine, word)
            if result["outcome"] == "rejected":
                assert result["path"] is None
                continue
            path = result["path"]
            assert path[0] == {"state": machine["start_state"], "position": 0}
            assert path[-1]["position"] == len(word) and path[-1]["state"] in machine["accept_states"]
            for before, after in zip(path, path[1:]):
                read = word[before["position"]:after["position"]]
                assert len(read) <= 1
                assert after["state"] in machine["transitions"][before["state"]][read]


def test_the_active_states_after_each_symbol():
    assert NFA(**ENDS_01).run("001")["active"] == [["q0"], ["q0", "q1"], ["q0", "q1"], ["q0", "q2"]]


def test_an_epsilon_cycle_ends():
    nfa = NFA(states=["p", "q"], alphabet=["a"], start_state="p", accept_states=[],
              transitions={"p": {"": ["q"]}, "q": {"": ["p"]}})
    assert nfa.run("aaa")["outcome"] == "rejected"
    assert subset_construction(nfa)["subsets"] == {"A": ["p", "q"], "B": []}


def test_a_symbol_outside_the_alphabet_is_refused_not_rejected():
    with pytest.raises(MachineError, match="not in the alphabet"):
        NFA(**ENDS_01).run("0x1")


def test_a_dfa_over_the_state_limit_is_refused_not_cut_short():
    # "The 9th symbol from the end is 1" needs 2**9 = 512 DFA states.
    states = [f"q{i}" for i in range(10)]
    transitions = {"q0": {"0": ["q0"], "1": ["q0", "q1"]}}
    for i in range(1, 9):
        transitions[f"q{i}"] = {"0": [f"q{i + 1}"], "1": [f"q{i + 1}"]}
    nfa = NFA(states=states, alphabet=["0", "1"], start_state="q0", accept_states=["q9"], transitions=transitions)
    with pytest.raises(MachineError, match="more than 256 states"):
        subset_construction(nfa)


@pytest.mark.parametrize("change", [
    {"start_state": "nowhere"},
    {"accept_states": ["nowhere"]},
    {"transitions": {"nowhere": {"0": ["q0"]}}},
    {"transitions": {"q0": {"x": ["q0"]}}},
    {"transitions": {"q0": {"0": ["nowhere"]}}},
    {"states": ["q0", "q0", "q1", "q2"]},
    {"states": [f"q{i}" for i in range(121)]},
    {"states": ["q0", "q1", "q2", ""]},
    {"states": ["q0", "q1", "q2", "\ud800"]},
    {"alphabet": ["0", "1", "10"]},
    {"alphabet": ["0", "1", "1"]},
    {"alphabet": ["0", "1", "\u03b5"]},
    {"accept_state": ["q2"]},       # a misspelt field must not be silently ignored
])
def test_a_machine_that_does_not_hold_together_is_refused(change):
    with pytest.raises(ValueError):
        NFA(**{**ENDS_01, **change})


def test_a_conversion_that_changes_the_language_is_an_error():
    with pytest.raises(ConversionError):
        check_same(lambda word: "1" in word, lambda word: False, ["0", "1"])


def test_the_check_covers_fewer_lengths_for_a_large_alphabet():
    assert check_same(len, len, list("0123456789")) == {"max_length": 3, "words": 1111}
    assert check_same(len, len, []) == {"max_length": 6, "words": 1}


def test_find_run_returns_the_run_and_keeps_the_three_answers_apart():
    class Counter:
        def start(self, word):
            return 0

        def moves(self, config, word):
            yield config + 1

        def is_accepting(self, config, word):
            return config == 3

    assert find_run(Counter(), "", 100) == (True, [0, 1, 2, 3])
    assert find_run(Counter(), "", 2) == (None, None)
    assert simulate(Counter(), "", 2) is None


def test_a_target_listed_many_times_is_kept_once():
    nfa = NFA(states=["p"], alphabet=["a"], start_state="p", accept_states=[],
              transitions={"p": {"a": ["p"] * 5000}})
    assert nfa.transitions == {"p": {"a": ["p"]}}


def test_steps_too_long_to_send_are_left_out_but_the_dfa_is_not():
    # "The 8th symbol from the end is 1", with 36 symbols and long names: 256 DFA states, 9216 steps.
    names = [f"state-number-{i:07d}" for i in range(9)]
    symbols = list("10abcdefghijklmnopqrstuvwxyz23456789")
    transitions = {names[0]: {s: [names[0]] + ([names[1]] if s == "1" else []) for s in symbols}}
    for i in range(1, 8):
        transitions[names[i]] = {s: [names[i + 1]] for s in symbols}
    nfa = NFA(states=names, alphabet=symbols, start_state=names[0], accept_states=[names[8]],
              transitions=transitions)
    result = subset_construction(nfa)
    assert len(result["dfa"].states) == 256 and len(result["subsets"]) == 256
    assert result["steps"] is None and "too large" in result["steps_note"]


def worst_nfa():
    """120 states, 256 DFA states of about 115 NFA states each, 36 symbols, dense epsilon moves."""
    symbols = list("10abcdefghijklmnopqrstuvwxyz23456789")
    core = [f"{i}" for i in range(9)]
    rest = [f"{i}" for i in range(9, 120)]
    transitions = {core[0]: {s: [core[0]] + ([core[1]] if s == "1" else []) for s in symbols}}
    for i in range(1, 8):
        transitions[core[i]] = {s: [core[i + 1]] for s in symbols}
    transitions[core[0]][""] = [rest[0]]
    for i, state in enumerate(rest):
        transitions[state] = {"": rest[i + 1:i + 40]}
    return {"states": core + rest, "alphabet": symbols, "start_state": core[0], "accept_states": [core[8]],
            "transitions": transitions}


def test_the_largest_nfa_stays_fast_and_small():
    machine = worst_nfa()
    assert len(json.dumps({"nfa": machine}, separators=(",", ":"))) < 64 * 1024   # it fits in one request
    started = time.perf_counter()
    nfa = NFA(**machine)
    converted = subset_construction(nfa)
    run = nfa.run("1" * 200)
    assert time.perf_counter() - started < 10     # well under a second without coverage
    assert len(converted["dfa"].states) == 256 and converted["steps"] is None
    sent = {**converted, "dfa": converted["dfa"].model_dump()}
    assert len(json.dumps(sent)) < 1_000_000 and len(json.dumps(run)) < 1_000_000
