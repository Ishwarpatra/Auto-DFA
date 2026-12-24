"""The smallest NFA: known sizes, a brute-force check, and the endpoint."""
import itertools

import pytest
from fastapi.testclient import TestClient

import api
from core.machines import NFA, MachineError, minimal_nfa
from tests.reference import words
from tests.reference_machines import nfa_accepts, random_nfa
from tests.test_nfa import A_STAR_B_STAR, ENDS_01


def machine(states, alphabet, accept, transitions, start="q0"):
    return {"states": states, "alphabet": alphabet, "start_state": start,
            "accept_states": accept, "transitions": transitions}


def from_end(k):
    """Words over {a, b} whose k-th letter from the end is a."""
    states = [f"q{i}" for i in range(k + 1)]
    rows = {"q0": {"a": ["q0", "q1"], "b": ["q0"]}}
    for i in range(1, k):
        rows[f"q{i}"] = {"a": [f"q{i + 1}"], "b": [f"q{i + 1}"]}
    return machine(states, ["a", "b"], [f"q{k}"], rows)


def divisible_by(n):
    states = [f"q{i}" for i in range(n)]
    rows = {f"q{i}": {"0": [f"q{2 * i % n}"], "1": [f"q{(2 * i + 1) % n}"]} for i in range(n)}
    return machine(states, ["0", "1"], ["q0"], rows)


def same_words(first, second, max_length=8):
    return all(nfa_accepts(first, word) == nfa_accepts(second, word)
               for word in words("".join(first["alphabet"]), max_length))


def smallest(nfa):
    result = minimal_nfa(NFA(**nfa))
    return result, result["nfa"].model_dump()


@pytest.mark.parametrize("nfa, nfa_states, dfa_states", [
    (ENDS_01, 3, 3),
    (from_end(2), 3, 4),
    (from_end(3), 4, 8),
    (A_STAR_B_STAR, 2, 3),
    (machine(["q0", "q1"], ["a"], ["q0"], {"q0": {"a": ["q1"]}, "q1": {"a": ["q0"]}}), 2, 2),
    (divisible_by(5), 5, 5),
    (machine(["q0"], ["a", "b"], [], {}), 1, 1),                                   # no word at all
    (machine(["q0"], ["a"], ["q0"], {}), 1, 2),                                    # only the empty word
    (machine(["q0"], ["a", "b"], ["q0"], {"q0": {"a": ["q0"], "b": ["q0"]}}), 1, 1),
    (machine(["q0", "q1", "q2"], ["a", "b"], ["q2"], {"q0": {"a": ["q1"]}, "q1": {"b": ["q2"]}}), 3, 4),
])
def test_known_sizes(nfa, nfa_states, dfa_states):
    result, answer = smallest(nfa)
    assert (result["states"], result["dfa_states"]) == (nfa_states, dfa_states)
    assert len(answer["states"]) == nfa_states
    assert same_words(nfa, answer)
    assert all("" not in row for row in answer["transitions"].values()), "no epsilon moves"


def every_small_nfa():
    """All NFAs over {a, b} with one or two states and no epsilon moves, starting in q0."""
    for n in (1, 2):
        states = [f"q{i}" for i in range(n)]
        targets = [list(chosen) for size in range(n + 1) for chosen in itertools.combinations(states, size)]
        for row in itertools.product(targets, repeat=2 * n):
            transitions = {s: {"a": row[2 * i], "b": row[2 * i + 1]} for i, s in enumerate(states)}
            for accept in targets:
                yield machine(states, ["a", "b"], accept, transitions)


def signature(nfa):
    # A DFA for two states has at most four, so words up to length 7 tell any two apart.
    return tuple(nfa_accepts(nfa, word) for word in words("ab", 7))


@pytest.fixture(scope="module")
def truly_smallest():
    """{language: (fewest states, one such NFA)} for every language two states can accept."""
    found = {}
    for nfa in every_small_nfa():
        found.setdefault(signature(nfa), (len(nfa["states"]), nfa))  # one-state machines come first
    return found


def test_every_language_of_one_or_two_states_gets_its_true_size(truly_smallest):
    assert len(truly_smallest) > 20
    for states, nfa in truly_smallest.values():
        result, answer = smallest(nfa)
        assert result["states"] == states, nfa
        assert same_words(nfa, answer), nfa


def test_random_machines_are_never_given_too_few_or_too_many_states(truly_smallest):
    for seed in range(150):
        nfa = {**random_nfa(seed), "alphabet": ["a", "b"]}
        try:
            result, answer = smallest(nfa)
        except MachineError:
            continue
        assert same_words(nfa, answer), seed
        if not any("" in row for row in nfa["transitions"].values()):
            assert result["states"] <= len(nfa["states"]), seed
        known = truly_smallest.get(signature(answer))
        if result["states"] <= 2:
            assert known is not None and known[0] == result["states"], seed
        else:
            assert known is None, f"seed {seed}: two states are enough"


@pytest.mark.parametrize("nfa", [divisible_by(13), from_end(4)])
def test_a_machine_past_the_limit_is_refused(nfa):
    with pytest.raises(MachineError, match="more than 12 states"):
        minimal_nfa(NFA(**nfa))


def test_a_search_that_would_take_too_long_is_refused(monkeypatch):
    from core.machines import minimal
    monkeypatch.setattr(minimal, "MAX_MINIMAL_WORK", 5)
    with pytest.raises(MachineError, match="too long"):
        minimal_nfa(NFA(**from_end(3)))


def test_running_out_of_time_while_tidying_still_gives_the_answer(monkeypatch):
    from core.machines import minimal
    monkeypatch.setattr(minimal, "MAX_TIDY_WORK", 0)
    result, answer = smallest(from_end(3))
    assert result["states"] == 4
    assert same_words(from_end(3), answer)


def test_a_language_of_no_symbols():
    for accept, states in (([], 1), (["q0"], 1)):
        result, answer = smallest(machine(["q0"], [], accept, {}))
        assert (result["states"], answer["accept_states"]) == (states, accept)


def test_the_endpoint():
    api.limiter.reset()
    client = TestClient(api.app)
    reply = client.post("/machines/nfa/minimise", json={"nfa": from_end(3)})
    assert reply.status_code == 200
    body = reply.json()
    assert set(body) == {"nfa", "states", "dfa_states", "note", "checked"}
    assert body["states"] == 4 and body["dfa_states"] == 8 and body["nfa"]["machine"] == "nfa"
    refused = client.post("/machines/nfa/minimise", json={"nfa": divisible_by(13)})
    assert refused.status_code == 400 and "12 states" in refused.json()["detail"]["error"]
