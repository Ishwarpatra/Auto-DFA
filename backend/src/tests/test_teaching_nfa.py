"""The NFA lesson and exercises: every answer is judged a second time by tests/reference_machines.py."""
import json
import time

import pytest
from fastapi.testclient import TestClient

import api
from api import app
from core.machines import MachineError
from core.teaching import content
from core.teaching.compare import find_difference
from core.teaching.content import mark
from tests.reference import words
from tests.reference_machines import nfa_accepts, random_nfa, same_language

EXERCISES = {e["id"]: e for e in
             json.loads((content.CONTENT / "exercises" / "nfa.json").read_text(encoding="utf-8"))}
DRAW = sorted(i for i, e in EXERCISES.items() if e["kind"] == "draw_nfa")
CONVERT = sorted(i for i, e in EXERCISES.items() if e["kind"] == "nfa_to_dfa")


def nfa(rows, accept, start=None, alphabet="01"):
    """rows: {state: {symbol or "": "target target"}}."""
    return {"states": list(rows), "alphabet": list(alphabet), "start_state": start or next(iter(rows)),
            "accept_states": accept.split(),
            "transitions": {s: {a: t.split() for a, t in row.items()} for s, row in rows.items()}}


def both(state):
    return {"0": state, "1": state}


# What each exercise asks, as plain Python.
RULES = {
    "nfa-01": lambda w: "11" in w,
    "nfa-02": lambda w: w.endswith("01"),
    "nfa-03": lambda w: len(w) >= 2 and w[-2] == "1",
    "nfa-04": lambda w: len(w) >= 3 and w[-3] == "0",
    "nfa-05": lambda w: w.startswith("1") or w.endswith("00"),
    "nfa-06": lambda w: len(w) % 2 == 0 or len(w) % 3 == 0,
    "nfa-07": lambda w: "10" not in w,
    "nfa-08": lambda w: len(w) >= 2 and w[1] == "0",
    "nfa-09": lambda w: "01" not in w,
    "nfa-10": lambda w: "101" in w,
    "nfa-11": lambda w: w == "ab" * (len(w) // 2),
}

# One NFA a student could hand in for each drawing exercise.
SOLUTIONS = {
    "nfa-01": nfa({"a": {"0": "a", "1": "a b"}, "b": {"1": "c"}, "c": both("c")}, "c"),
    "nfa-02": nfa({"a": {"0": "a b", "1": "a"}, "b": {"1": "c"}, "c": {}}, "c"),
    "nfa-03": nfa({"a": {"0": "a", "1": "a b"}, "b": both("c"), "c": {}}, "c"),
    "nfa-04": nfa({"a": {"0": "a b", "1": "a"}, "b": both("c"), "c": both("d"), "d": {}}, "d"),
    "nfa-05": nfa({"s": {"": "p r"}, "p": {"1": "q"}, "q": both("q"),
                   "r": {"0": "r t", "1": "r"}, "t": {"0": "u"}, "u": {}}, "q u"),
    "nfa-06": nfa({"s": {"": "a x"}, "a": both("b"), "b": both("a"),
                   "x": both("y"), "y": both("z"), "z": both("x")}, "a x"),
    "nfa-07": nfa({"a": {"0": "a", "": "b"}, "b": {"1": "b"}}, "b"),
}


def test_there_are_about_ten_exercises_of_two_kinds():
    assert sorted(EXERCISES) == sorted(RULES)
    assert sorted(SOLUTIONS) == DRAW and len(DRAW) >= 5 and len(CONVERT) >= 3
    for exercise in EXERCISES.values():
        assert exercise["topic"] == "nfa" and exercise["reviewed"] is False and exercise["hints"]


@pytest.mark.parametrize("identifier", sorted(RULES))
def test_the_reference_answer_matches_the_rule(identifier):
    exercise, rule = EXERCISES[identifier], RULES[identifier]
    expected = content.reference(dict(exercise))
    for word in words(exercise["alphabet"], 9):
        assert expected.accepts(word) == rule(word), word
    assert all(rule(w) for w in exercise["must_accept"]) and not any(rule(w) for w in exercise["must_reject"])


@pytest.mark.parametrize("identifier", CONVERT)
def test_the_given_nfa_of_a_conversion_accepts_what_the_rule_says(identifier):
    given = EXERCISES[identifier]["machine"]
    for word in words(given["alphabet"], 9):
        assert nfa_accepts(given, word) == RULES[identifier](word), word
    assert len(given["states"]) <= content.MAX_NFA_ANSWER_STATES


@pytest.mark.parametrize("identifier", DRAW)
def test_a_right_nfa_is_marked_correct(identifier):
    solution = SOLUTIONS[identifier]
    assert all(nfa_accepts(solution, w) == RULES[identifier](w) for w in words("01", 9))
    result = mark(identifier, solution)
    assert result["status"] == "correct", result
    assert result["counterexample"] is None


@pytest.mark.parametrize("identifier", DRAW)
def test_a_changed_nfa_is_wrong_exactly_when_the_rule_says_so(identifier):
    solution, rule = SOLUTIONS[identifier], RULES[identifier]
    for state in solution["states"]:
        flipped = dict(solution, accept_states=sorted(set(solution["accept_states"]) ^ {state}))
        brute = next((w for w in words("01", 10) if nfa_accepts(flipped, w) != rule(w)), None)
        result = mark(identifier, flipped)
        if brute is None:
            assert result["status"] == "correct", (state, result)
            continue
        assert result["status"] == "wrong", (state, result)
        word = result["counterexample"]
        assert word == brute
        assert result["should_accept"] == rule(word)
        assert len(result["your_sets"]) == len(word) + 1
        if nfa_accepts(flipped, word):
            assert result["your_path"][0] == flipped["start_state"]
            assert result["your_path"][-1] in flipped["accept_states"]
        else:
            assert result["your_path"] is None


@pytest.mark.parametrize("identifier", CONVERT)
def test_the_dfa_of_a_conversion_is_marked_by_equivalence(identifier):
    from core.teaching.minimise import minimise_steps
    expected = content.reference(dict(EXERCISES[identifier]))
    given = EXERCISES[identifier]["machine"]
    for dfa in (expected.model_dump(), minimise_steps(expected)["minimal"]):
        assert mark(identifier, dfa)["status"] == "correct"
    wrong = expected.model_dump()
    wrong["accept_states"] = sorted(set(wrong["accept_states"]) ^ {wrong["start_state"]})
    result = mark(identifier, wrong)
    assert result["status"] == "wrong" and result["counterexample"] == ""
    assert result["should_accept"] == nfa_accepts(given, "")
    assert same_language(given, expected)


def test_no_given_machine_answers_another_exercise():
    every = content._folder("exercises")
    answers = {i: content.reference(dict(e)) for i, e in every.items()}
    for identifier in CONVERT:
        given = content.reference(dict(every[identifier]))
        for other, expected in answers.items():
            if other != identifier and set(expected.alphabet) == set(given.alphabet):
                assert find_difference(expected, given) is not None, (identifier, other)


def test_random_nfas_are_judged_as_the_reference_runner_judges_them():
    exercise = "nfa-02"
    for seed in range(300):
        machine = random_nfa(seed)
        renamed = {"a": "0", "b": "1", "": ""}
        machine = {
            "states": machine["states"], "start_state": machine["start_state"],
            "accept_states": machine["accept_states"], "alphabet": ["0", "1"],
            "transitions": {s: {renamed[a]: t for a, t in row.items()} for s, row in machine["transitions"].items()},
        }
        brute = next((w for w in words("01", 10) if nfa_accepts(machine, w) != RULES[exercise](w)), None)
        result = mark(exercise, machine)
        assert (result["status"], result["counterexample"]) == \
            (("correct", None) if brute is None else ("wrong", brute)), seed


@pytest.mark.parametrize("change,part", [
    ({"states": [f"q{i}" for i in range(9)], "start_state": "q0"}, "at most 8"),
    ({"states": []}, "between 1 and 8"),
    ({"states": ["a", "a"]}, "same name"),
    ({"start_state": "zz"}, "start state"),
    ({"accept_states": ["zz"]}, "accepting state"),
    ({"transitions": {"zz": {}}}, "not one of the states"),
    ({"transitions": {"a": {"2": ["a"]}}}, "outside the alphabet"),
    ({"transitions": {"a": {"0": ["zz"]}}}, "not one of the states"),
    ({"transitions": {"a": {"0": "a"}}}, "list of states"),
    ({"states": ["a" * 30], "start_state": "a" * 30, "accept_states": [], "transitions": {}}, "20"),
])
def test_things_that_are_not_nfas(change, part):
    machine = {**nfa({"a": both("a")}, "a"), **change}
    result = mark("nfa-01", machine)
    assert result["status"] == "not_a_machine" and part in result["message"], result


def test_a_dfa_exercise_given_lists_of_states_is_not_a_machine():
    machine = {"states": ["a"], "start_state": "a", "accept_states": [], "transitions": {"a": {"0": ["a"], "1": "a"}}}
    for identifier in ("dfa-01", "minimisation-01", "nfa-08"):
        assert mark(identifier, machine)["status"] == "not_a_machine"


def test_an_nfa_with_no_arrows_at_all_can_be_marked():
    machine = {"states": ["a"], "start_state": "a", "accept_states": [], "transitions": {}}
    result = mark("nfa-01", machine)
    assert result["status"] == "wrong" and result["counterexample"] == "11"


@pytest.mark.parametrize("failure", [MachineError("too many states"), __import__("core").machines.ConversionError("x")])
def test_a_failed_conversion_is_never_marked_correct(monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(content, "subset_construction", fail)
    assert mark("nfa-01", SOLUTIONS["nfa-01"])["status"] == "unchecked"
    assert mark("nfa-03", SOLUTIONS["nfa-03"])["status"] == "unchecked"


# ---------------------------------------------------------------------------
# Over HTTP: what is sent out, and how much work one request can cause
# ---------------------------------------------------------------------------

@pytest.fixture
def client():
    api.limiter.reset()
    with TestClient(app) as test_client:
        yield test_client
    api.limiter.reset()


def test_marking_an_nfa_over_http(client):
    body = client.post("/teaching/mark", json={"exercise_id": "nfa-03", "machine": SOLUTIONS["nfa-03"]}).json()
    assert body["status"] == "correct"
    loose = dict(SOLUTIONS["nfa-03"], accept_states=["b", "c"])
    body = client.post("/teaching/mark", json={"exercise_id": "nfa-03", "machine": loose}).json()
    assert body["status"] == "wrong" and body["counterexample"] == "1" and body["your_path"] == ["a", "b"]


def test_reference_answers_never_leave_the_server(client):
    shown = client.get("/teaching/exercises?topic=nfa").json()
    assert sorted(e["id"] for e in shown) == sorted(EXERCISES)
    for exercise in shown:
        assert not {"answer", "must_accept", "must_reject"} & set(exercise)
        assert ("machine" in exercise) == (exercise["kind"] == "nfa_to_dfa")


def test_the_largest_allowed_answers_are_marked_quickly_with_small_replies(client):
    states = [f"s{i}" for i in range(8)]
    chain = {s: {"0": [t], "1": [t]} for s, t in zip(states[1:], states[2:])}
    seventh_from_end = {"states": states, "start_state": "s0", "accept_states": ["s7"],
                        "transitions": {"s0": {"0": ["s0"], "1": ["s0", "s1"]}, **chain}}
    everything = {"states": states, "start_state": "s0", "accept_states": states,
                  "transitions": {s: {a: states for a in ("0", "1", "")} for s in states}}
    for machine in (seventh_from_end, everything):
        for identifier in ("nfa-01", "nfa-06"):
            started = time.perf_counter()
            response = client.post("/teaching/mark", json={"exercise_id": identifier, "machine": machine})
            assert response.status_code == 200 and response.json()["status"] == "wrong"
            assert time.perf_counter() - started < 2 and len(response.content) < 5_000


@pytest.mark.parametrize("machine", [
    {"states": ["a"] * 100, "start_state": "a", "accept_states": [], "transitions": {}},
    {"states": ["a"], "start_state": "a", "accept_states": [], "transitions": {"a": {"0": ["a"] * 1000}}},
    {"states": ["a"], "start_state": "a", "accept_states": [], "transitions": {f"q{i}": {} for i in range(100)}},
    {"states": ["a"], "start_state": "a", "accept_states": [], "transitions": {"a": {str(i): [] for i in range(99)}}},
    {"states": ["a"], "start_state": "a", "accept_states": [], "transitions": {"a": {"0" * 100: ["a"]}}},
])
def test_oversized_nfa_answers_are_refused(client, machine):
    response = client.post("/teaching/mark", json={"exercise_id": "nfa-01", "machine": machine})
    assert response.status_code == 422 and len(response.content) < 5_000


def test_the_nfa_lesson_is_served(client):
    lesson = client.get("/teaching/lessons/nfa-basics").json()
    assert [b for b in lesson["blocks"] if "subset" in b and b["result"]["steps"]]
    assert client.get("/teaching/syllabi/kiit").json()["topics"][1]["lesson"] == "nfa-basics"


def test_the_numbers_the_lesson_states_about_its_conversions():
    first, second = [b["result"] for b in content.lesson("nfa-basics")["blocks"] if "subset" in b]
    assert list(first["subsets"].values()) == [["q0"], ["q0", "q1"], ["q0", "q1", "q2"]]
    assert second["subsets"][second["dfa"]["start_state"]] == ["p", "q", "r"]
    empty = next(name for name, states in second["subsets"].items() if not states)
    for word in words("01", 6):
        state = second["dfa"]["start_state"]
        for symbol in word:
            state = second["dfa"]["transitions"][state][symbol]
        assert (state == empty) == ("0" in word and "1" in word), word


def test_the_lesson_allows_for_an_epsilon_move_where_a_symbol_arrow_is_missing():
    lesson = content.lesson("nfa-basics")
    machine = [b["nfa"] for b in lesson["blocks"] if "nfa" in b][1]
    assert "0" not in machine["transitions"][machine["start_state"]] and nfa_accepts(machine, "000")
    said = " ".join(b.get("text", "") for b in lesson["blocks"])
    assert "no arrow for the next symbol and no ε move stops there" in said


HUGE = "k" * 60_000


@pytest.mark.parametrize("path,extra", [("mark", {}), ("minimise", {"alphabet": ["0"]})])
@pytest.mark.parametrize("transitions", [{HUGE: {}}, {"a": {HUGE: "a"}}, {"a": {HUGE: 5}}])
def test_a_refusal_does_not_repeat_an_oversized_key(client, path, extra, transitions):
    machine = {"states": ["a"], "start_state": "a", "accept_states": [], "transitions": transitions, **extra}
    body = {"machine": machine, "exercise_id": "nfa-01"}
    response = client.post(f"/teaching/{path}", json=body)
    assert response.status_code == 422 and len(response.content) < 1_000, len(response.content)
