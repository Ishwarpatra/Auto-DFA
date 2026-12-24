"""Turing machines with a step limit."""
import pytest

from core.machines import TuringMachine, simulate
from tests.reference import words
from tests.reference_machines import random_tm, tm_run

# a^n b^n c^n: cross off one a, one b and one c per pass.
ABC = {
    "states": ["q0", "q1", "q2", "q3", "q4", "yes"], "alphabet": ["a", "b", "c"],
    "tape_alphabet": ["a", "b", "c", "X", "Y", "Z", "_"], "blank": "_",
    "start_state": "q0", "accept_states": ["yes"],
    "transitions": {
        "q0": {"a": ["q1", "X", "R"], "Y": ["q4", "Y", "R"], "_": ["yes", "_", "R"]},
        "q1": {"a": ["q1", "a", "R"], "Y": ["q1", "Y", "R"], "b": ["q2", "Y", "R"]},
        "q2": {"b": ["q2", "b", "R"], "Z": ["q2", "Z", "R"], "c": ["q3", "Z", "L"]},
        "q3": {"a": ["q3", "a", "L"], "b": ["q3", "b", "L"], "Y": ["q3", "Y", "L"], "Z": ["q3", "Z", "L"],
               "X": ["q0", "X", "R"]},
        "q4": {"Y": ["q4", "Y", "R"], "Z": ["q4", "Z", "R"], "_": ["yes", "_", "R"]},
    },
}
# Binary +1: go to the right end, then carry leftwards.
PLUS_ONE = {
    "states": ["right", "carry", "done"], "alphabet": ["0", "1"], "tape_alphabet": ["0", "1", "_"], "blank": "_",
    "start_state": "right", "accept_states": ["done"],
    "transitions": {
        "right": {"0": ["right", "0", "R"], "1": ["right", "1", "R"], "_": ["carry", "_", "L"]},
        "carry": {"1": ["carry", "0", "L"], "0": ["done", "1", "L"], "_": ["done", "1", "L"]},
    },
}


def moving(transitions):
    return TuringMachine(states=["p", "q"], alphabet=["a"], tape_alphabet=["a", "_"], blank="_",
                         start_state="p", accept_states=[], transitions=transitions)


def cells(result):
    first = result["final_tape"]["first"]
    return {first + i: s for i, s in enumerate(result["final_tape"]["cells"]) if s != "_"}


def test_an_bn_cn():
    machine = TuringMachine(**ABC)
    for word in words("abc", 8):
        n = len(word) // 3
        belongs = word == "a" * n + "b" * n + "c" * n
        assert machine.run(word)["outcome"] == ("accepted" if belongs else "rejected"), word
    assert machine.run("a" * 30 + "b" * 30 + "c" * 30)["outcome"] == "accepted"


def test_adding_one_leaves_the_answer_on_the_tape():
    machine = TuringMachine(**PLUS_ONE)
    for number in range(200):
        result = machine.run(format(number, "b"))
        assert result["outcome"] == "accepted"
        assert "".join(result["final_tape"]["cells"]) == format(number + 1, "b"), number


def test_the_path_is_the_start_tape_plus_one_change_per_step():
    result = TuringMachine(**PLUS_ONE).run("1")
    assert result["tape"] == ["1"] and result["limit"] == 10_000
    assert result["path"] == [
        {"state": "right", "head": 1, "wrote": "1", "move": "R"},
        {"state": "carry", "head": 0, "wrote": "_", "move": "L"},
        {"state": "carry", "head": -1, "wrote": "0", "move": "L"},
        {"state": "done", "head": -2, "wrote": "1", "move": "L"},
    ]
    assert result["final_tape"] == {"first": -1, "cells": ["1", "0"]}
    assert "repeats_step" not in result


def test_a_repeated_configuration_is_a_loop_not_a_rejection():
    bounce = moving({"p": {"_": ["q", "_", "R"]}, "q": {"_": ["p", "_", "L"]}})
    result = bounce.run("")
    assert result["outcome"] == "loops" and result["repeats_step"] == 0 and len(result["path"]) == 2
    # The shared simulator only says "does not accept", which is why run() is separate.
    assert simulate(bounce, "", 100) is False


def test_writing_and_erasing_in_a_circle_is_a_loop():
    circle = moving({"p": {"_": ["q", "a", "R"], "a": ["q", "_", "R"]},
                     "q": {"_": ["p", "_", "L"], "a": ["p", "a", "L"]}})
    result = circle.run("")
    assert result["outcome"] == "loops" and result["repeats_step"] == 0 and len(result["path"]) == 4


@pytest.mark.parametrize("transitions", [
    {"p": {"_": ["p", "_", "R"]}},                                  # walks right for ever
    {"p": {"_": ["p", "a", "L"]}},                                  # writes for ever
])
def test_a_machine_that_is_still_running_is_undecided_not_rejected(transitions):
    result = moving(transitions).run("")
    assert result["outcome"] == "undecided" and len(result["path"]) == 10_000


def test_the_limit_counts_steps_exactly():
    machine = TuringMachine(**PLUS_ONE)
    assert machine.run("1", max_steps=4)["outcome"] == "accepted"
    assert machine.run("1", max_steps=3)["outcome"] == "undecided"


@pytest.mark.parametrize("first", range(0, 2000, 500))
def test_random_machines_agree_with_a_second_simulator(first):
    for seed in range(first, first + 500):
        machine = random_tm(seed)
        model = TuringMachine(**machine)
        for word in words("ab", 3):
            outcome, steps, tape = tm_run(machine, word, 60)
            result = model.run(word, max_steps=60)
            assert (result["outcome"], len(result["path"]), cells(result)) == (outcome, steps, tape), \
                f"seed {seed}, word {word!r}"
            if outcome != "undecided":
                assert simulate(model, word, 200) is (outcome == "accepted"), f"seed {seed}, word {word!r}"


@pytest.mark.parametrize("change", [
    {"blank": "#"},
    {"blank": "a"},
    {"alphabet": ["a", "b", "c", "d"]},
    {"start_state": "nowhere"},
    {"accept_states": ["nowhere"]},
    {"transitions": {"q0": {"a": ["nowhere", "a", "R"]}}},
    {"transitions": {"q0": {"d": ["q0", "a", "R"]}}},
    {"transitions": {"q0": {"a": ["q0", "d", "R"]}}},
    {"transitions": {"q0": {"a": ["q0", "a", "S"]}}},
    {"transitions": {"yes": {"a": ["q0", "a", "R"]}}},      # an accept state stops the machine
    {"reject_states": ["q0"]},
])
def test_a_machine_that_does_not_hold_together_is_refused(change):
    with pytest.raises(ValueError):
        TuringMachine(**{**ABC, **change})


def test_a_loop_is_found_when_two_cells_hash_alike():
    # In Python hash(-1) == hash(-2), so tapes that differ only there once looked the same.
    machine = TuringMachine(
        states=["l0", "l1", "p0", "p1", "p4"], alphabet=[], tape_alphabet=["X", "_"], blank="_",
        start_state="l0", accept_states=[], transitions={
            "l0": {"_": ["l1", "_", "L"]},
            "l1": {"_": ["p0", "_", "L"]},
            "p0": {"X": ["p1", "X", "R"], "_": ["p1", "_", "R"]},
            "p1": {"X": ["p0", "X", "L"], "_": ["p4", "X", "L"]},
            "p4": {"X": ["p4", "_", "R"], "_": ["p1", "X", "R"]},
        })
    assert machine.run("")["outcome"] == "loops"
