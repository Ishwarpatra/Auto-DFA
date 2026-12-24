"""minimise_steps: the table-filling method, with a string that separates each pair."""
import itertools
import random

import pytest

from core.models import DFA
from core.product import ProductConstructionEngine
from core.teaching import minimise
from core.teaching.compare import find_difference
from core.teaching.minimise import minimise_steps
from tests.reference import minimal_size, run


def dfa(transitions, accept, alphabet=("0", "1"), start="q0"):
    return DFA(states=list(transitions), alphabet=list(alphabet), transitions=transitions,
               start_state=start, accept_states=list(accept))


def random_dfa(rng):
    states = [f"q{i}" for i in range(rng.randint(1, 7))]
    partial = rng.random() < 0.4
    transitions = {s: {a: rng.choice(states) for a in "01" if not partial or rng.random() < 0.8}
                   for s in states}
    return dfa(transitions, [s for s in states if rng.random() < 0.4])


def run_from(machine, state, word):
    """Where a walk from `state` ends, as accept or reject; a missing arrow rejects."""
    for symbol in word:
        state = machine["transitions"].get(state, {}).get(symbol)
        if state is None:
            return False
    return state in machine["accept_states"]


def check(machine):
    """Everything the steps claim, re-run."""
    steps = minimise_steps(machine)
    table = {
        "transitions": {s: dict(machine.transitions.get(s, {})) for s in machine.states},
        "accept_states": machine.accept_states,
    }
    trap = steps["added_trap"]
    if trap:
        table["transitions"][trap] = {a: trap for a in machine.alphabet}
        for state in steps["states"]:
            for symbol in machine.alphabet:
                table["transitions"][state].setdefault(symbol, trap)

    marked = {}
    for number, round_ in enumerate(steps["rounds"]):
        assert round_["round"] == number
        for mark in round_["marked"]:
            first, second = mark["pair"]
            word = mark["word"]
            assert len(word) == number
            assert run_from(table, first, word) != run_from(table, second, word)
            if number:
                symbol, earlier = mark["because"]["symbol"], mark["because"]["pair"]
                assert word[0] == symbol
                assert [table["transitions"][first][symbol], table["transitions"][second][symbol]] in (
                    earlier, earlier[::-1])
            marked[frozenset(mark["pair"])] = word

    # unmarked pairs are exactly the pairs inside one group, and every state is in one group
    group_of = {state: i for i, group in enumerate(steps["groups"]) for state in group}
    assert sorted(group_of) == sorted(steps["states"])
    for first, second in itertools.combinations(steps["states"], 2):
        assert (frozenset((first, second)) not in marked) == (group_of[first] == group_of[second])

    minimal = DFA(**steps["minimal"])
    assert find_difference(machine, minimal) is None
    assert len(minimal.states) == len(steps["groups"]) == minimal_size(machine)
    assert len(minimal.states) == len(ProductConstructionEngine().minimize(machine).states)
    return steps


@pytest.mark.parametrize("seed", range(8))
def test_random_machines(seed):
    rng = random.Random(seed)
    for _ in range(100):
        check(random_dfa(rng))


def test_textbook_case_divisible_by_four():
    machine = dfa({"r0": {"0": "r0", "1": "r1"}, "r1": {"0": "r2", "1": "r3"},
                   "r2": {"0": "r0", "1": "r1"}, "r3": {"0": "r2", "1": "r3"}}, ["r0"], start="r0")
    steps = check(machine)
    assert steps["groups"] == [["r0"], ["r1", "r3"], ["r2"]]
    assert steps["removed"] == [] and steps["added_trap"] is None
    assert steps["minimal"]["states"] == ["r0", "{r1,r3}", "r2"]
    first_round = {tuple(m["pair"]): m["word"] for m in steps["rounds"][0]["marked"]}
    assert first_round == {("r0", "r1"): "", ("r0", "r2"): "", ("r0", "r3"): ""}
    second_round = {tuple(m["pair"]): m["word"] for m in steps["rounds"][1]["marked"]}
    assert second_round == {("r1", "r2"): "0", ("r2", "r3"): "0"}


def test_unreachable_states_are_removed_and_listed():
    machine = dfa({"q0": {"0": "q0", "1": "q0"}, "q1": {"0": "q0", "1": "q1"}}, ["q0"])
    steps = check(machine)
    assert steps["removed"] == ["q1"] and steps["states"] == ["q0"]


def test_missing_arrows_get_a_trap_state_with_an_unused_name():
    machine = dfa({"trap": {"1": "q1"}, "q1": {}}, ["q1"], start="trap")
    steps = check(machine)
    assert steps["added_trap"] == "trap1" and "trap1" in steps["states"]


def test_merged_names_never_collide_with_an_existing_state():
    machine = dfa({"q0": {"0": "a", "1": "b"}, "a": {"0": "{a,b}", "1": "{a,b}"},
                   "b": {"0": "{a,b}", "1": "{a,b}"}, "{a,b}": {"0": "{a,b}", "1": "{a,b}"}},
                  ["a", "b"])
    steps = check(machine)
    assert len(set(steps["minimal"]["states"])) == len(steps["minimal"]["states"])


def test_every_distinguishing_word_runs_as_claimed_on_the_machine_itself():
    machine = dfa({"q0": {"0": "q1", "1": "q0"}, "q1": {"0": "q1", "1": "q2"},
                   "q2": {"0": "q2", "1": "q2"}}, ["q2"])
    for round_ in minimise_steps(machine)["rounds"]:
        for mark in round_["marked"]:
            first, second = (dfa(machine.transitions, machine.accept_states, start=s) for s in mark["pair"])
            assert run(first, mark["word"]) != run(second, mark["word"])


def test_too_many_states_is_refused():
    n = minimise.MAX_STATES + 1
    machine = dfa({f"q{i}": {"0": f"q{(i + 1) % n}", "1": "q0"} for i in range(n)}, ["q0"])
    with pytest.raises(ValueError):
        minimise_steps(machine)


def test_broken_machine_is_refused():
    with pytest.raises(ValueError):
        minimise_steps(dfa({"q0": {"0": "q9", "1": "q0"}}, []))


def test_a_result_that_fails_its_check_is_never_returned(monkeypatch):
    monkeypatch.setattr(minimise, "find_difference", lambda first, second: object())
    with pytest.raises(RuntimeError):
        minimise_steps(dfa({"q0": {"0": "q0", "1": "q0"}}, ["q0"]))
