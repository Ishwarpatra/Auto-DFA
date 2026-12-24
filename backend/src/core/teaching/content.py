"""
Course content from the files in content/, and the marking of exercises.

Adding a university is adding a file to content/syllabi; no code changes. The
files are read once. Nothing about a student is stored.
"""
import copy
import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..architect import ArchitectAgent
from ..machines import NFA, ConversionError, find_run, subset_construction
from ..machines.limits import MAX_NAME_LENGTH
from ..models import DFA, LogicSpec
from ..validator import DeterministicValidator
from .compare import find_difference
from .explain import explain
from .meanings import show
from .minimise import minimise_steps

CONTENT = Path(__file__).resolve().parents[2] / "content"
MAX_ANSWER_STATES = 32
# Eight NFA states give at most 256 DFA states, the limit of the subset construction.
MAX_NFA_ANSWER_STATES = 8


class NotFound(KeyError):
    """There is no lesson, exercise or syllabus with this id."""


@lru_cache(maxsize=None)
def _read(path: str) -> Any:
    return json.loads((CONTENT / path).read_text(encoding="utf-8"))


def _folder(name: str) -> Dict[str, Any]:
    """Every entry of every file in a folder, by id."""
    entries: Dict[str, Any] = {}
    for path in sorted((CONTENT / name).glob("*.json")):
        data = _read(f"{name}/{path.name}")
        for entry in data if isinstance(data, list) else [data]:
            entries[entry["id"]] = entry
    return entries


def _entry(folder: str, identifier: str) -> Dict[str, Any]:
    # Looked up by id, never used as a file name.
    entries = _folder(folder)
    if identifier not in entries:
        raise NotFound(identifier)
    return copy.deepcopy(entries[identifier])


def topics() -> List[Dict[str, str]]:
    return copy.deepcopy(_read("topics.json"))


def syllabi() -> List[Dict[str, Any]]:
    keys = ("id", "name", "order_confirmed", "reviewed")
    return [{key: data[key] for key in keys} for data in _folder("syllabi").values()]


def syllabus(identifier: str) -> Dict[str, Any]:
    """One university's topics, each saying whether there is a lesson for it yet."""
    data = _entry("syllabi", identifier)
    titles = {topic["id"]: topic["title"] for topic in topics()}
    lesson_of = {lesson["topic"]: lesson["id"] for lesson in _folder("lessons").values()}
    for topic in data["topics"]:
        topic["title"] = titles[topic["id"]]
        topic["lesson"] = lesson_of.get(topic["id"])
        topic["status"] = "available" if topic["lesson"] else "coming_later"
    return data


def lessons() -> List[Dict[str, Any]]:
    keys = ("id", "topic", "title", "reviewed")
    order = [topic["id"] for topic in _read("topics.json")]
    found = sorted(_folder("lessons").values(), key=lambda data: order.index(data["topic"]))
    return [{key: data[key] for key in keys} for data in found]


def lesson(identifier: str, level: str = "beginner") -> Dict[str, Any]:
    """A lesson with its examples built, checked and explained."""
    data = _entry("lessons", identifier)
    for block in data["blocks"]:
        if "example" in block:
            spec = LogicSpec(**block["example"])
            dfa = ArchitectAgent("none").design(spec)
            block["explanation"] = explain(spec, dfa, level)
            block["dfa"] = dfa.model_dump()
        elif "minimise" in block:
            block["steps"] = minimise_steps(DFA(**block["minimise"]))
        elif "subset" in block:
            result = subset_construction(NFA(**block["subset"]))
            block["result"] = {**result, "dfa": result["dfa"].model_dump()}
    return data


_PUBLIC = ("id", "topic", "kind", "question", "alphabet", "hints", "reviewed", "machine")


def exercises(topic: Optional[str] = None) -> List[Dict[str, Any]]:
    """The exercises as a student sees them: the answers stay here."""
    return [
        copy.deepcopy({key: data[key] for key in _PUBLIC if key in data})
        for data in _folder("exercises").values()
        if topic is None or data["topic"] == topic
    ]


def reference(exercise: Dict[str, Any]) -> Optional[DFA]:
    """The machine an answer is compared with, or None if it cannot be checked."""
    if exercise["kind"] == "minimise_dfa":
        return DFA(**exercise["machine"])
    if exercise["kind"] == "nfa_to_dfa":
        return subset_construction(NFA(**exercise["machine"]))["dfa"]
    if "nfa" in exercise["answer"]:
        return subset_construction(NFA(**exercise["answer"]["nfa"]))["dfa"]
    spec = LogicSpec(alphabet=list(exercise["alphabet"]), **exercise["answer"])
    dfa = ArchitectAgent("none").design(spec)
    valid, _ = DeterministicValidator().validate(dfa, spec)
    return dfa if valid else None


def mark(identifier: str, machine: Dict[str, Any]) -> Dict[str, Any]:
    """
    Mark a submitted machine: {states, start_state, accept_states, transitions}.
    The transitions are state -> symbol -> state, and for an exercise that asks
    for an NFA they are state -> symbol or "" (epsilon) -> list of states.

    status is one of: correct, wrong (with a shortest counterexample, which may
    be the empty string), not_minimal, not_a_machine, or unchecked. Only an exact
    comparison on strings of every length gives correct.
    """
    exercise = _entry("exercises", identifier)
    states = machine["states"]
    start, accept, transitions = machine["start_state"], machine["accept_states"], machine["transitions"]
    symbols = sorted(exercise["alphabet"])
    if exercise["kind"] == "draw_nfa":
        return _mark_nfa(exercise, machine, symbols)

    problem = _problem(states, start, accept, transitions, symbols)
    if problem:
        return _result("not_a_machine", problem)
    missing = [{"state": state, "symbol": symbol}
               for state in states for symbol in symbols if symbol not in transitions.get(state, {})]
    if missing:
        first = missing[0]
        return _result(
            "not_a_machine",
            f'Your machine has no arrow from {first["state"]} on "{first["symbol"]}". A DFA here needs one '
            "arrow for each state and symbol; use a trap state for strings that can never be accepted.",
            missing=missing,
        )

    student = DFA(states=states, alphabet=symbols, transitions=transitions,
                  start_state=start, accept_states=accept)
    try:
        expected = reference(exercise)
        if expected is None:
            return _result("unchecked", "This exercise could not be checked, so your answer is not marked.")
        difference = find_difference(expected, student)
    except ValueError:
        return _result("unchecked", "Your answer could not be checked, so it is not marked.")

    if difference is not None:
        word, should_accept = difference.word, difference.first_accepts
        path = [start]
        for symbol in word:
            path.append(transitions[path[-1]][symbol])
        does, should = ("rejects", "accept") if should_accept else ("accepts", "reject")
        return _result("wrong", f"Your machine {does} {show(word)}, but it should {should} it.",
                       counterexample=word, should_accept=should_accept, your_path=path)

    if exercise["kind"] == "minimise_dfa":
        steps = minimise_steps(student)
        smallest = len(steps["minimal"]["states"])
        if len(states) > smallest:
            if steps["removed"]:
                why = f"No string reaches {steps['removed'][0]}."
            else:
                group = next(group for group in steps["groups"] if len(group) > 1)
                why = f"No string tells {group[0]} and {group[1]} apart, so they can be merged."
            return _result("not_minimal", f"Your machine accepts the right strings but has {len(states)} "
                                          f"states, and {smallest} are enough. {why}")
    return _result("correct", "Correct: your machine agrees with the answer on strings of every length.")


def _mark_nfa(exercise: Dict[str, Any], machine: Dict[str, Any], symbols: List[str]) -> Dict[str, Any]:
    states, transitions = machine["states"], machine["transitions"]
    problem = _problem(states, machine["start_state"], machine["accept_states"], transitions, symbols, nfa=True)
    if problem:
        return _result("not_a_machine", problem)
    try:
        student = NFA(alphabet=symbols, **{key: machine[key] for key in
                                           ("states", "start_state", "accept_states", "transitions")})
        expected = reference(exercise)
        if expected is None:
            return _result("unchecked", "This exercise could not be checked, so your answer is not marked.")
        difference = find_difference(expected, subset_construction(student)["dfa"])
    except (ValueError, ConversionError):
        return _result("unchecked", "Your answer could not be checked, so it is not marked.")
    if difference is None:
        return _result("correct", "Correct: your machine agrees with the answer on strings of every length.")

    word, should_accept = difference.word, difference.first_accepts
    active = [student.closure([student.start_state])]
    for symbol in word:
        active.append(student.closure(student.move(active[-1], symbol)))
    _, run = find_run(student, word, max_configurations=len(states) * (len(word) + 1))
    does, should = ("rejects", "accept") if should_accept else ("accepts", "reject")
    return _result("wrong", f"Your machine {does} {show(word)}, but it should {should} it.",
                   counterexample=word, should_accept=should_accept,
                   your_path=None if run is None else [state for state, _ in run],
                   your_sets=[student.ordered(found) for found in active])


def _problem(states, start, accept, transitions, symbols, nfa: bool = False) -> Optional[str]:
    """Why this is not a machine at all, or None."""
    limit = MAX_NFA_ANSWER_STATES if nfa else MAX_ANSWER_STATES
    if not states or len(states) > limit:
        return ("An NFA here has at most 8 states: it needs between 1 and 8." if nfa
                else f"A machine here has between 1 and {limit} states.")
    if nfa and any(len(state) > MAX_NAME_LENGTH or not state.isprintable() for state in states):
        return f"A state name has at most {MAX_NAME_LENGTH} printable characters."
    if len(set(states)) != len(states):
        return "Two states have the same name."
    if start not in states:
        return "The start state is not one of the states."
    if not set(accept) <= set(states):
        return "An accepting state is not one of the states."
    if not set(transitions) <= set(states):
        return "An arrow leaves a state that is not one of the states."
    labels = set(symbols) | ({""} if nfa else set())
    for row in transitions.values():
        if not set(row) <= labels:
            return f"An arrow is labelled with a symbol outside the alphabet {{{', '.join(symbols)}}}."
        if nfa and not all(isinstance(targets, list) for targets in row.values()):
            return "In an NFA each symbol leads to a list of states."
        if not nfa and not all(isinstance(target, str) for target in row.values()):
            return "In a DFA each arrow leads to one state, not to a list."
        targets = {t for found in row.values() for t in found} if nfa else set(row.values())
        if not targets <= set(states):
            return "An arrow leads to a state that is not one of the states."
    return None


def _result(status: str, message: str, **extra: Any) -> Dict[str, Any]:
    return {"status": status, "message": message, "counterexample": None, "should_accept": None,
            "your_path": None, "your_sets": None, "missing": [], **extra}
