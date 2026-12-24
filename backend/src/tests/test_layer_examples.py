"""
The layer view (frontend/src/layers) shows the machines and grammars stored in
examples.json. This keeps that file equal to what the backend produces, and
checks each example against a rule written here in plain Python, on every word
of up to 10 symbols.

After a deliberate change to the builders, rewrite the file from backend/src:
    python tests/test_layer_examples.py
"""
import itertools
import json
import re
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1]
LAYERS = SRC.parents[1] / "frontend" / "src" / "layers"
EXAMPLES = LAYERS / "examples.json"
MAX_LENGTH = 10

# id: (prompt, the rule the example must follow, what each grammar variable stands for)
CASES = {
    "contains-01": ("contains '01'", lambda word: "01" in word, {"S": "q0", "A": "q1", "B": "q2"}),
    "toy-name": ("starts with 'a' over {a,1}", lambda word: word.startswith("a"),
                 {"S": "q0", "A": "q1", "B": "q_dead"}),
}


def current():
    """Each example as the backend produces it."""
    from core.analyst import AnalystAgent
    from core.architect import ArchitectAgent
    from core.grammar import GrammarBuilder
    from core.validator import DeterministicValidator

    analyst = AnalystAgent(model_name="test")
    architect = ArchitectAgent(model_name="test")
    examples = {}
    for name, (prompt, _, _) in CASES.items():
        spec = analyst.analyze(prompt)
        dfa = architect.design(spec)
        valid, message = DeterministicValidator().validate(dfa, spec)
        if not valid:
            raise ValueError(f"{prompt}: {message}")
        body = dfa.model_dump()
        del body["reasoning"]  # free text, not shown
        grammar = GrammarBuilder.format_grammar(GrammarBuilder.build_from_dfa(dfa))
        examples[name] = {"prompt": prompt, "grammar": grammar, "dfa": body}
    return examples


def stored():
    return json.loads(EXAMPLES.read_text(encoding="utf-8"))


def words(alphabet):
    for length in range(MAX_LENGTH + 1):
        for letters in itertools.product(alphabet, repeat=length):
            yield "".join(letters)


def productions(grammar):
    """The rules in the text the view shows: {variable: [(terminal, variable) or None]}."""
    rules = {}
    for line in grammar.splitlines()[2:]:  # after "Start symbol: S" and "Productions:"
        left, right = line.split("->")
        rules[left.strip()] = [
            None if part.strip() == "ε" else (part.strip()[0], part.strip()[1:])
            for part in right.split("|")
        ]
    return rules


def generated(rules, start="S"):
    """Every word of up to MAX_LENGTH symbols that the grammar derives."""
    found, sentential = set(), {("", start)}
    for _ in range(MAX_LENGTH + 1):
        following = set()
        for prefix, variable in sentential:
            for rule in rules[variable]:
                if rule is None:
                    found.add(prefix)
                else:
                    following.add((prefix + rule[0], rule[1]))
        sentential = following
    return found


def test_the_stored_examples_are_what_the_backend_produces():
    assert stored() == current()


@pytest.mark.parametrize("name", CASES)
def test_the_machine_follows_the_rule(name):
    from core.machines.dfa import DFA

    dfa = DFA(**stored()[name]["dfa"])
    rule = CASES[name][1]
    wrong = [word for word in words(dfa.alphabet) if dfa.accepts(word) != rule(word)]
    assert wrong == []


@pytest.mark.parametrize("name", CASES)
def test_the_grammar_generates_exactly_the_words_of_the_rule(name):
    example = stored()[name]
    rule = CASES[name][1]
    assert generated(productions(example["grammar"])) == {w for w in words(example["dfa"]["alphabet"]) if rule(w)}


@pytest.mark.parametrize("name", CASES)
def test_the_grammar_variables_are_the_states_the_notes_say(name):
    """One rule Q -> aP for each arrow q to p on a, and Q -> ε for each accept state."""
    example = stored()[name]
    states = CASES[name][2]
    dfa = example["dfa"]
    rules = productions(example["grammar"])
    assert set(rules) == set(states) and sorted(states.values()) == sorted(dfa["states"])
    for variable, state in states.items():
        arrows = {(symbol, target) for symbol, target in dfa["transitions"][state].items()}
        assert {(rule[0], states[rule[1]]) for rule in rules[variable] if rule} == arrows
        assert (None in rules[variable]) == (state in dfa["accept_states"])
    notes = " ".join(json.loads((LAYERS / "layers.json").read_text(encoding="utf-8"))["exampleNotes"][name])
    for variable, state in states.items():
        assert re.search(rf"\b{variable} (stands )?for (state )?{state}\b", notes), (variable, state)


def test_the_toy_name_is_the_regular_expression_the_notes_give():
    notes = json.loads((LAYERS / "layers.json").read_text(encoding="utf-8"))["exampleNotes"]["toy-name"]
    expression = "a(a|1)*"
    assert any(expression in note for note in notes)
    rule = CASES["toy-name"][1]
    assert all(bool(re.fullmatch(expression, word)) == rule(word) for word in words("a1"))


def test_the_toy_name_cannot_be_finished_from_the_dead_variable():
    rules = productions(stored()["toy-name"]["grammar"])
    assert generated(rules, start="B") == set()


if __name__ == "__main__":
    sys.path.insert(0, str(SRC))
    EXAMPLES.write_text(json.dumps(current(), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {EXAMPLES}")
