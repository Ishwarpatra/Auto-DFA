"""
Explain a DFA in the order EXPLAINING.md describes, from templates. No model is used.

Only a DFA that the validator proves equal to the request is explained. Every
state meaning comes from running a tracker (meanings.py) beside the DFA over every
pair of states that any string can reach, so a meaning holds for strings of every
length. Anything that does not check out gives no explanation.
"""
from collections import deque
from itertools import combinations
from typing import Any, Dict, List, Optional, Set, Tuple

from ..models import DFA, LogicSpec
from ..validator import DeterministicValidator
from .compare import find_difference
from .meanings import Tracker, describe, show, tracker_for
from .minimise import minimise_steps

LEVELS = ("beginner", "exam")
MAX_STATES = 30
MAX_SYMBOLS = 16  # hexadecimal
# Pairs of (DFA state, tracker state) walked before giving up.
MAX_PAIRS = 5_000
# A meaning longer than this, or made of more facts, is replaced by example strings.
MAX_FACTS = 3
MAX_MEANING = 260
EXAMPLES = 5
# The table of pairs that shows why each state is needed is given up to this size.
MAX_WHY_STATES = 8

_DEAD = "Nothing read from here can make the string accepted."
_ALWAYS = "Every continuation from here is accepted."


class Unexplained(ValueError):
    """No explanation is given. The message is safe to show."""


def explain(spec: LogicSpec, dfa: DFA, level: str = "beginner") -> Dict[str, Any]:
    """The explanation of a DFA for a request. Raises Unexplained if it cannot be checked."""
    if level not in LEVELS:
        raise Unexplained(f"The level must be one of: {', '.join(LEVELS)}.")
    if len(dfa.states) > MAX_STATES or len(dfa.alphabet) > MAX_SYMBOLS:
        raise Unexplained(f"This automaton is too large to explain (at most {MAX_STATES} states "
                          f"and {MAX_SYMBOLS} symbols).")
    valid, message = DeterministicValidator().validate(dfa, spec)
    if not valid:
        raise Unexplained(f"Only a checked automaton is explained. {message}")
    symbols = sorted(dfa.alphabet)
    if any(symbol not in dfa.transitions.get(state, {}) for state in dfa.states for symbol in symbols):
        raise Unexplained("Only an automaton with every arrow is explained.")

    try:
        tracker = tracker_for(spec, spec.alphabet)
        language = describe(spec)
    except ValueError as error:
        raise Unexplained(str(error)) from None

    facts_of = _facts_by_state(dfa, tracker, symbols)
    order, words_to = _walk(dfa, symbols)
    order += [state for state in dfa.states if state not in order]
    states = _meanings(dfa, tracker, symbols, order, facts_of, words_to)
    accept = set(dfa.accept_states)
    shortest = sorted(((word, state) for state in words_to for word in words_to[state]),
                      key=lambda pair: (len(pair[0]), pair[0]))

    result: Dict[str, Any] = {
        "level": level,
        "language": language,
        "reading": f"The app read the request as: {language} Check that this is what you meant.",
        "remember": " ".join(tracker.remember),
        "accepted_examples": [word for word, state in shortest if state in accept][:EXAMPLES],
        "rejected_examples": [word for word, state in shortest if state not in accept][:EXAMPLES],
        "states": states,
        "arrows": _arrows(dfa, tracker, symbols, order, facts_of, states),
        "walks": _walks(dfa, symbols),
        "mistake": _mistake(dfa, symbols, order),
        "your_turn": _your_turn(dfa, symbols, order),
    }
    if level == "exam":
        result["argument"] = _argument(dfa, states, tracker, facts_of)
        result["why_needed"], result["can_be_merged"] = _why_needed(dfa)
    return result


def _facts_by_state(dfa: DFA, tracker: Tracker, symbols: List[str]) -> Dict[str, List[Any]]:
    """The tracker states that occur together with each DFA state."""
    accept = set(dfa.accept_states)
    first = (dfa.start_state, tracker.start)
    seen = {first}
    queue = deque([first])
    found: Dict[str, List[Any]] = {}
    while queue:
        state, fact = queue.popleft()
        if tracker.accepts(fact) != (state in accept):
            raise Unexplained("The meanings of the states could not be checked against this automaton.")
        found.setdefault(state, []).append(fact)
        for symbol in symbols:
            pair = (dfa.transitions[state][symbol], tracker.step(fact, symbol))
            if pair not in seen:
                if len(seen) >= MAX_PAIRS:
                    raise Unexplained("This automaton is too large to explain.")
                seen.add(pair)
                queue.append(pair)
    return found


def _walk(dfa: DFA, symbols: List[str]) -> Tuple[List[str], Dict[str, List[str]]]:
    """States in reading order from the start, and the shortest strings reaching each."""
    words_to: Dict[str, List[str]] = {dfa.start_state: [""]}
    order = [dfa.start_state]
    queue = deque([(dfa.start_state, "")])
    while queue:
        state, word = queue.popleft()
        for symbol in symbols:
            following = dfa.transitions[state][symbol]
            words = words_to.setdefault(following, [])
            if not words:
                order.append(following)
            if len(words) < EXAMPLES:
                words.append(word + symbol)
                queue.append((following, word + symbol))
    return order, words_to


def _reachable_from(dfa: DFA, state: str) -> Set[str]:
    seen = {state}
    queue = [state]
    for current in queue:
        for following in dfa.transitions[current].values():
            if following not in seen:
                seen.add(following)
                queue.append(following)
    return seen


def _meanings(dfa, tracker, symbols, order, facts_of, words_to) -> List[Dict[str, Any]]:
    accept = set(dfa.accept_states)
    # What can be true in each state: one tuple of sentences for each tracker state.
    said = {state: list(dict.fromkeys(tracker.facts(fact) for fact in found))
            for state, found in facts_of.items()}
    states = []
    for state in order:
        examples = words_to.get(state, [])[:3]
        entry: Dict[str, Any] = {"id": state, "accepting": state in accept,
                                 "start": state == dfa.start_state, "examples": examples}
        if state not in said:
            entry.update(kind="unreachable", meaning="No string reaches this state.")
            states.append(entry)
            continue
        onward = _reachable_from(dfa, state)
        note = _DEAD if not onward & accept else _ALWAYS if onward <= accept else ""
        meaning, count = _joined(state, said)
        if count <= MAX_FACTS and len(meaning) <= MAX_MEANING:
            entry.update(kind="facts", meaning=f"{meaning} {note}".strip())
        else:
            listed = ", ".join(show(word) for word in examples)
            entry.update(kind="examples", meaning=f"{note} Reached by, for example, {listed}.".strip())
        states.append(entry)

    # Two states with the same words do not tell a student apart, so each gets an example.
    meanings = [entry["meaning"] for entry in states]
    for entry, meaning in zip(states, meanings):
        if meanings.count(meaning) > 1 and entry["examples"]:
            entry["meaning"] = f"{meaning} For example, {show(entry['examples'][0])}."
    return states


def _joined(state: str, said: Dict[str, List[Tuple[str, ...]]]) -> Tuple[str, int]:
    """The words for a state, and how many alternatives they list."""
    facts = said[state]
    if len(facts) == 1:
        return " ".join(facts[0]), 1
    # What all the alternatives share is enough on its own if it is true in no other state.
    common = [sentence for sentence in facts[0] if all(sentence in other for other in facts[1:])]
    if common and not any(set(common) <= set(fact)
                          for other, others in said.items() if other != state for fact in others):
        return " ".join(common), 1
    listed = " ".join(f"({i}) {' '.join(fact)}" for i, fact in enumerate(facts, 1))
    return f"One of these holds: {listed}", len(facts)


def _now(state: Dict[str, Any]) -> str:
    """What is true after an arrow into this state, as the reason for that arrow."""
    if state["kind"] != "examples":
        return f"Now: {state['meaning']}"
    listed = ", ".join(show(word) for word in state["examples"])
    note = next((f" {note}" for note in (_DEAD, _ALWAYS) if state["meaning"].startswith(note)), "")
    return f"There is no short description of {state['id']}; strings that reach it include {listed}.{note}"


def _arrows(dfa, tracker, symbols, order, facts_of, states) -> List[Dict[str, str]]:
    entry_of = {state["id"]: state for state in states}
    arrows = []
    for state in order:
        for symbol in symbols:
            target = dfa.transitions[state][symbol]
            reasons = {tracker.reason(fact, symbol, tracker.step(fact, symbol))
                       for fact in facts_of.get(state, [])}
            only = reasons.pop() if len(reasons) == 1 else None
            if state not in facts_of:
                reason = "No string reaches the state this arrow leaves."
            elif only:
                reason = only
            elif target == state:
                reason = "What the machine remembers does not change."
            else:
                reason = _now(entry_of[target])
            arrows.append({"from": state, "symbol": symbol, "to": target, "reason": reason})
    return arrows


def _path(dfa: DFA, word: str) -> List[str]:
    path = [dfa.start_state]
    for symbol in word:
        path.append(dfa.transitions[path[-1]][symbol])
    return path


def _walks(dfa: DFA, symbols: List[str]) -> List[Dict[str, Any]]:
    """One accepted and one rejected string, long enough to be worth following if there is one."""
    accept = set(dfa.accept_states)
    longest = len(dfa.states) + 8
    # by_length[n]: for each state some string of length n reaches, one such string
    by_length: List[Dict[str, str]] = [{dfa.start_state: ""}]
    for _ in range(longest):
        following: Dict[str, str] = {}
        for state, word in by_length[-1].items():
            for symbol in symbols:
                following.setdefault(dfa.transitions[state][symbol], word + symbol)
        by_length.append(following)

    walks = []
    for wanted in (True, False):
        for length in [*range(4, longest + 1), 3, 2, 1, 0]:
            words = [word for state, word in by_length[length].items() if (state in accept) == wanted]
            if words:
                word = max(words, key=lambda w: len(set(_path(dfa, w))))
                walks.append({"word": word, "path": _path(dfa, word), "accepted": wanted})
                break
    return walks


def _mistake(dfa: DFA, symbols: List[str], order: List[str]) -> Optional[Dict[str, Any]]:
    """
    One arrow moved, and a string the changed machine gets wrong. It shows that the
    arrow matters; it is not a claim about how often students make this mistake.
    """
    start = dfa.start_state
    changes = [(state, symbol, start) for state in order for symbol in symbols if state != start]
    changes += [(state, symbol, other) for state in order for symbol in symbols for other in order]
    for state, symbol, other in changes:
        actual = dfa.transitions[state][symbol]
        if other == actual:
            continue
        transitions = {name: dict(row) for name, row in dfa.transitions.items()}
        transitions[state][symbol] = other
        changed = DFA(states=dfa.states, alphabet=dfa.alphabet, transitions=transitions,
                      start_state=start, accept_states=dfa.accept_states)
        difference = find_difference(dfa, changed)
        if difference is None:
            continue
        verdict = "reject" if difference.first_accepts else "accept"
        return {
            "change": {"from": state, "symbol": symbol, "to": actual, "instead": other},
            "word": difference.word,
            "should_accept": difference.first_accepts,
            "text": f'If the arrow from {state} on "{symbol}" led to {other} instead of {actual}, '
                    f"the machine would wrongly {verdict} {show(difference.word)}.",
        }
    return None


def _your_turn(dfa: DFA, symbols: List[str], order: List[str]) -> Dict[str, str]:
    state, symbol = next(
        ((state, symbol) for state in order[1:] for symbol in symbols if dfa.transitions[state][symbol] != state),
        (dfa.start_state, symbols[0]),
    )
    return {
        "question": f'The machine is in {state} and reads "{symbol}". Which state comes next?',
        "state": state,
        "symbol": symbol,
        "answer": dfa.transitions[state][symbol],
    }


def _argument(dfa: DFA, states: List[Dict[str, Any]], tracker: Tracker,
              facts_of: Dict[str, List[Any]]) -> Optional[List[str]]:
    """
    Why the machine is right, by induction. Only when every state has a stated
    meaning, and no meaning fits two states.
    """
    if any(state["kind"] == "examples" for state in states):
        return None
    said = [facts for found in facts_of.values() for facts in {tracker.facts(fact) for fact in found}]
    if len(said) != len(set(said)):
        return None
    accepting = [state["id"] for state in states if state["accepting"] and state["kind"] == "facts"]
    named = ", ".join(accepting) if accepting else "none"
    return [
        "Claim: after reading any string w, the meaning of the state the machine is in is true of w.",
        f"Base case: before anything is read the machine is in {dfa.start_state}, "
        "and its meaning is true of the empty string.",
        "Step: if the meaning of p is true of w and the arrow from p on a leads to q, "
        "then the meaning of q is true of wa. Check this for each arrow.",
        "So, by induction on the length of w, the claim holds for every string.",
        f"The accepting states ({named}) are exactly those whose meanings put w in the language, "
        "so the machine accepts exactly these strings.",
    ]


def _why_needed(dfa: DFA) -> Tuple[Optional[List[Dict[str, Any]]], List[List[str]]]:
    """For each pair of states, a continuation that only one of them accepts."""
    steps = minimise_steps(dfa)
    merged = [group for group in steps["groups"] if len(group) > 1]
    if len(steps["states"]) > MAX_WHY_STATES:
        return None, merged
    words = {tuple(mark["pair"]): mark["word"] for round_ in steps["rounds"] for mark in round_["marked"]}
    return [
        {"states": [p, q], "word": words[(p, q)]}
        for p, q in combinations(steps["states"], 2) if (p, q) in words
    ], merged
