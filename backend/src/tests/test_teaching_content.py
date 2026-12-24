"""The course files: syllabi, lessons, claims and exercises, and the marking of answers."""
import json
import re

import pytest

from core.machines import NFA, subset_construction
from core.models import DFA
from core.teaching import compare, content
from core.teaching.compare import find_difference
from core.teaching.content import NotFound, mark
from tests.reference import counterexample, minimal_size, run, words
from tests.reference_machines import nfa_accepts, same_language

# What each exercise asks, as plain Python. This is the second opinion on every answer.
RULES = {
    "dfa-01": lambda w: "01" in w,
    "dfa-02": lambda w: w.endswith("1"),
    "dfa-03": lambda w: w.count("1") % 2 == 0,
    "dfa-04": lambda w: w.startswith("ab"),
    "dfa-05": lambda w: "11" not in w,
    "dfa-06": lambda w: w.endswith("00"),
    "dfa-07": lambda w: len(w) <= 2,
    "dfa-08": lambda w: int(w or "0", 2) % 3 == 0,
    "dfa-09": lambda w: w.startswith("1") and w.endswith("0"),
    "dfa-10": lambda w: w.count("a") % 3 == 0,
    "dfa-11": lambda w: w.count("0") % 2 == 0 and w.count("1") % 2 == 0,
    "minimisation-01": lambda w: w.endswith("1"),
    "minimisation-02": lambda w: "1" in w,
    "minimisation-03": lambda w: len(w) % 2 == 0,
    "minimisation-04": lambda w: w.startswith("1"),
    "minimisation-05": lambda w: True,
    "minimisation-06": lambda w: False,
    "minimisation-07": lambda w: w.startswith("0"),
    "minimisation-08": lambda w: "00" in w,
    "minimisation-09": lambda w: len(w) >= 2,
    "minimisation-10": lambda w: w.endswith("ab"),
}

# The NFA exercises have their own tests, in test_teaching_nfa.py.
EXERCISES = {e["id"]: e for path in sorted((content.CONTENT / "exercises").glob("*.json"))
             for e in json.loads(path.read_text(encoding="utf-8")) if e["topic"] != "nfa"}
ALL_EXERCISES = {e["id"]: e for path in sorted((content.CONTENT / "exercises").glob("*.json"))
                 for e in json.loads(path.read_text(encoding="utf-8"))}


def answer(dfa):
    return {"states": list(dfa.states), "start_state": dfa.start_state,
            "accept_states": list(dfa.accept_states),
            "transitions": {s: dict(row) for s, row in dfa.transitions.items()}}


def smallest_answer(identifier):
    from core.teaching.minimise import minimise_steps
    return DFA(**minimise_steps(content.reference(EXERCISES[identifier]))["minimal"])


# ---------------------------------------------------------------------------
# Exercises
# ---------------------------------------------------------------------------

def test_every_exercise_has_a_rule_and_there_are_about_ten_of_each():
    assert sorted(EXERCISES) == sorted(RULES)
    for topic in ("dfa", "minimisation"):
        assert 10 <= sum(e["topic"] == topic for e in EXERCISES.values()) <= 12


@pytest.mark.parametrize("identifier", sorted(RULES))
def test_the_reference_answer_matches_the_rule(identifier):
    exercise, rule = EXERCISES[identifier], RULES[identifier]
    expected = content.reference(exercise)
    for word in words(exercise["alphabet"], 9):
        assert run(expected, word) == rule(word), word
    assert exercise["must_accept"] or exercise["must_reject"]
    assert all(rule(w) and run(expected, w) for w in exercise["must_accept"])
    assert all(not rule(w) and not run(expected, w) for w in exercise["must_reject"])
    assert exercise["hints"] and exercise["reviewed"] is False


@pytest.mark.parametrize("identifier", sorted(RULES))
def test_the_smallest_machine_is_marked_correct(identifier):
    smallest = smallest_answer(identifier)
    result = mark(identifier, answer(smallest))
    assert result["status"] == "correct", result
    assert result["counterexample"] is None


@pytest.mark.parametrize("identifier", sorted(RULES))
def test_flipping_any_state_is_marked_wrong_with_a_true_counterexample(identifier):
    smallest, rule = smallest_answer(identifier), RULES[identifier]
    for state in smallest.states:
        flipped = answer(smallest)
        flipped["accept_states"] = [s for s in smallest.states
                                    if (s in smallest.accept_states) != (s == state)]
        result = mark(identifier, flipped)
        assert result["status"] == "wrong", result
        word = result["counterexample"]
        machine = DFA(alphabet=smallest.alphabet, **flipped)
        assert run(machine, word) != rule(word)
        assert result["should_accept"] == rule(word)
        assert result["your_path"][0] == machine.start_state and len(result["your_path"]) == len(word) + 1
        # no shorter string is wrong
        assert all(run(machine, w) == rule(w) for w in words(smallest.alphabet, len(word) - 1))


@pytest.mark.parametrize("identifier", sorted(i for i in RULES if i.startswith("minimisation")))
def test_the_given_machine_is_not_already_minimal(identifier):
    given = DFA(**EXERCISES[identifier]["machine"])
    assert len(given.states) > minimal_size(given)
    result = mark(identifier, answer(given))
    assert result["status"] == "not_minimal", result
    assert f"{minimal_size(given)} are enough" in result["message"]


def test_a_bigger_but_right_drawing_is_correct_when_minimality_is_not_asked():
    given = EXERCISES["minimisation-01"]["machine"]  # also the language of dfa-02
    assert mark("dfa-02", answer(DFA(**given)))["status"] == "correct"


def test_the_empty_string_as_a_counterexample():
    nothing = {"states": ["q"], "start_state": "q", "accept_states": [], "transitions": {"q": {"0": "q", "1": "q"}}}
    result = mark("dfa-03", nothing)
    assert result["status"] == "wrong" and result["counterexample"] == "" and result["your_path"] == ["q"]
    assert "\u03b5" in result["message"]


def test_missing_arrows_are_listed_and_not_marked():
    partial = {"states": ["q0"], "start_state": "q0", "accept_states": [], "transitions": {"q0": {"0": "q0"}}}
    result = mark("dfa-01", partial)
    assert result["status"] == "not_a_machine" and result["missing"] == [{"state": "q0", "symbol": "1"}]
    assert 'no arrow from q0 on "1"' in result["message"]


@pytest.mark.parametrize("change", [
    {"states": []},
    {"states": ["q0", "q0"]},
    {"states": [f"q{i}" for i in range(content.MAX_ANSWER_STATES + 1)]},
    {"start_state": "q9"},
    {"accept_states": ["q9"]},
    {"transitions": {"q9": {"0": "q0"}}},
    {"transitions": {"q0": {"2": "q0", "0": "q0", "1": "q0"}}},
    {"transitions": {"q0": {"0": "q9", "1": "q0"}}},
])
def test_things_that_are_not_machines(change):
    machine = {"states": ["q0"], "start_state": "q0", "accept_states": [],
               "transitions": {"q0": {"0": "q0", "1": "q0"}}}
    assert mark("dfa-01", {**machine, **change})["status"] == "not_a_machine"


def test_what_cannot_be_checked_is_never_correct(monkeypatch):
    good = answer(smallest_answer("dfa-01"))
    monkeypatch.setattr(compare, "MAX_PAIRS", 1)
    assert mark("dfa-01", good)["status"] == "unchecked"
    monkeypatch.undo()
    monkeypatch.setattr(content, "reference", lambda exercise: None)
    assert mark("dfa-01", good)["status"] == "unchecked"


def test_a_reference_the_validator_rejects_is_not_used(monkeypatch):
    monkeypatch.setattr(content.DeterministicValidator, "validate", lambda self, dfa, spec: (False, "no"))
    assert content.reference(EXERCISES["dfa-01"]) is None


def test_students_never_receive_the_answers():
    shown = content.exercises()
    assert len(shown) == len(ALL_EXERCISES)
    for exercise in shown:
        assert not {"answer", "must_accept", "must_reject"} & set(exercise)
    assert all(e["topic"] == "dfa" for e in content.exercises("dfa"))
    assert content.exercises("turing") == []
    with pytest.raises(NotFound):
        mark("dfa-99", {})


# ---------------------------------------------------------------------------
# Lessons and claims
# ---------------------------------------------------------------------------

def claims():
    listed = re.findall(r"^- `([a-z]+-\d+)` (.+)$", (content.CONTENT / "claims.md").read_text("utf-8"), re.M)
    assert len({identifier for identifier, _ in listed}) == len(listed)
    return dict(listed)


LESSONS = ["dfa-basics", "nfa-basics", "minimisation-basics"]
BLOCKS = {"heading", "text", "example", "machine", "minimise", "nfa", "subset"}


def test_the_lessons_come_in_the_order_of_the_topics():
    assert [lesson["id"] for lesson in content.lessons()] == LESSONS


@pytest.mark.parametrize("identifier", LESSONS)
def test_every_sentence_of_a_lesson_is_listed_for_the_teacher(identifier):
    listed = claims()
    blocks = content.lesson(identifier)["blocks"]
    used = []
    for block in blocks:
        assert set(block) & BLOCKS
        if "text" in block:
            assert block["text"] == " ".join(listed[claim] for claim in block["claims"])
            used += block["claims"]
    prefix = identifier.split("-")[0][:3]
    assert sorted(used) == sorted(c for c in listed if c.startswith(prefix + "-"))


def test_every_hint_that_states_something_is_listed():
    listed = set(claims().values())
    for exercise in ALL_EXERCISES.values():
        for hint in exercise["hints"]:
            assert hint.endswith("?") or hint in listed, hint


@pytest.mark.parametrize("identifier", LESSONS)
@pytest.mark.parametrize("level", ["beginner", "exam"])
def test_every_lesson_machine_and_string_runs(identifier, level):
    data = content.lesson(identifier, level)
    assert data["reviewed"] is False
    for block in data["blocks"]:
        if "example" in block:
            assert block["explanation"]["level"] == level and block["explanation"]["walks"]
        if "machine" in block:
            machine = DFA(**block["machine"])
            for item in block["strings"]:
                assert run(machine, item["word"]) == item["accepted"]
        if "nfa" in block:
            for item in block["strings"]:
                assert nfa_accepts(block["nfa"], item["word"]) == item["accepted"]
        if "subset" in block:
            assert same_language(block["subset"], DFA(**block["result"]["dfa"]))
        if "minimise" in block:
            minimal = DFA(**block["steps"]["minimal"])
            assert find_difference(DFA(**block["minimise"]), minimal) is None


def test_what_the_lessons_say_about_their_examples():
    dfa_blocks = content.lesson("dfa-basics")["blocks"]
    shown = [b for b in dfa_blocks if "example" in b]
    predicates = [lambda w: "10" in w, lambda w: w.startswith("10"), lambda w: w.count("0") % 2 == 1]
    for block, rule in zip(shown, predicates):
        machine = DFA(**block["dfa"])
        assert all(run(machine, w) == rule(w) for w in words("01", 8))
    # dfa-20: these can never begin with 10, and the second example has a trap state for them
    assert any("cannot change that" in s["meaning"] for s in shown[1]["explanation"]["states"])
    last = next(b for b in dfa_blocks if "machine" in b)
    assert all(run(DFA(**last["machine"]), w) == w.endswith("10") for w in words("01", 8))  # dfa-25

    first, second = [b for b in content.lesson("minimisation-basics")["blocks"] if "minimise" in b]
    divisible = DFA(**first["minimise"])
    assert all(run(divisible, w) == (int(w or "0", 2) % 4 == 0) for w in words("01", 8))   # min-16
    assert divisible.transitions["r1"] == divisible.transitions["r3"]                        # min-17
    assert not {"r1", "r3"} & set(divisible.accept_states)
    assert second["steps"]["removed"] == ["q2"]                                             # min-18


# ---------------------------------------------------------------------------
# Syllabi
# ---------------------------------------------------------------------------

CORE = {"dfa", "nfa", "minimisation", "regex", "pumping_lemma", "closure", "grammars", "normal_forms",
        "pda", "turing", "undecidability"}
# The table in RESEARCH.md, typed a second time.
EXPECTED = {
    "kiit": CORE | {"pcp", "moore_mealy", "arden", "chomsky", "myhill_nerode", "decision_properties",
                    "state_elimination", "cyk"},
    "bput": CORE | {"pcp", "moore_mealy", "arden", "myhill_nerode"},
    "jntuh": CORE | {"pcp", "moore_mealy"},
    "anna": CORE | {"pcp", "chomsky", "p_np"},
    "aktu": CORE | {"pcp", "moore_mealy", "arden", "chomsky"},
    "vtu": CORE,
    "mumbai": CORE | {"pcp", "moore_mealy", "arden", "chomsky"},
}


def test_the_seven_universities_kiit_first_by_name():
    assert sorted(s["id"] for s in content.syllabi()) == sorted(EXPECTED)
    for summary in content.syllabi():
        assert summary["order_confirmed"] is False and summary["reviewed"] is False


@pytest.mark.parametrize("identifier", sorted(EXPECTED))
def test_each_syllabus_lists_the_researched_topics_in_one_order(identifier):
    data = content.syllabus(identifier)
    listed = [t["id"] for t in data["topics"]]
    assert len(listed) == len(set(listed)) and set(listed) == EXPECTED[identifier]
    order = [t["id"] for t in content.topics()]
    assert listed == sorted(listed, key=order.index)
    assert "not confirmed" in data["order_note"]
    assert not any("unit" in t for t in data["topics"])  # no unit numbers are invented
    for topic in data["topics"]:
        expected = "available" if topic["id"] in ("dfa", "nfa", "minimisation") else "coming_later"
        assert topic["status"] == expected and topic["title"]


def test_kiit_marks_which_version_names_each_topic():
    versions = {t["id"]: t["versions"] for t in content.syllabus("kiit")["topics"]}
    assert all(versions[t] == ["2022", "2026"] for t in CORE | {"pcp"})
    for topic in ("moore_mealy", "arden", "myhill_nerode", "decision_properties", "chomsky"):
        assert versions[topic] == ["2022"]
    assert versions["state_elimination"] == versions["cyk"] == ["2026"]


def test_unknown_ids_are_not_found():
    for call in (content.syllabus, content.lesson):
        with pytest.raises(NotFound):
            call("../topics")


def test_adding_a_university_needs_only_a_file(tmp_path, monkeypatch):
    import shutil
    shutil.copytree(content.CONTENT, tmp_path / "content")
    new = json.loads((content.CONTENT / "syllabi" / "vtu.json").read_text("utf-8"))
    new.update(id="new-university", name="New University")
    (tmp_path / "content" / "syllabi" / "new.json").write_text(json.dumps(new), encoding="utf-8")
    monkeypatch.setattr(content, "CONTENT", tmp_path / "content")
    content._read.cache_clear()
    try:
        assert content.syllabus("new-university")["topics"]
    finally:
        content._read.cache_clear()


def test_changing_a_returned_entry_does_not_change_the_next_one():
    content.topics()[0]["title"] = "changed"
    content.exercises()[0]["hints"].clear()
    content.syllabus("vtu")["topics"].clear()
    assert content.topics()[0]["title"] != "changed"
    assert content.exercises()[0]["hints"]
    assert content.syllabus("vtu")["topics"]


def test_counterexamples_are_shortest_according_to_an_independent_walk():
    for identifier in RULES:
        expected = content.reference(EXERCISES[identifier])
        assert counterexample(smallest_answer(identifier), [expected]) is None


def test_no_lesson_machine_answers_an_exercise():
    answers = {i: content.reference(dict(e)) for i, e in ALL_EXERCISES.items()}
    for lesson in content.lessons():
        for block in content.lesson(lesson["id"])["blocks"]:
            shown = block.get("dfa") or block.get("minimise") or block.get("machine")
            if "nfa" in block:
                shown = subset_construction(NFA(**block["nfa"]))["dfa"].model_dump()
            if "subset" in block:
                shown = block["result"]["dfa"]
            if not shown:
                continue
            for identifier, expected in answers.items():
                if set(expected.alphabet) == set(shown["alphabet"]):
                    assert find_difference(expected, DFA(**shown)) is not None, (lesson["id"], identifier)


# The branch named by each source document, or that none is recorded.
BRANCH_NOTES = {"anna": "Cyber Security", "jntuh": "CSIT", "aktu": "CSE", "vtu": "Business Systems",
                "bput": "not recorded", "mumbai": "not recorded", "kiit": "not checked"}


@pytest.mark.parametrize("identifier", sorted(BRANCH_NOTES))
def test_each_syllabus_says_which_branch_was_read(identifier):
    assert BRANCH_NOTES[identifier] in content.syllabus(identifier).get("note", "")


def test_the_2026_claim_says_no_more_than_the_source():
    listed = claims()
    # RESEARCH.md lists what was dropped; Chomsky is only missing from its table.
    assert "Chomsky" not in listed["syl-04"]
    assert "does not name the Chomsky hierarchy" in listed["syl-07"]
