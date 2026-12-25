"""Every example sentence the screens offer must give a machine, not a refusal."""
import json
import re
from pathlib import Path

import pytest

from core.analyst import AnalystAgent
from core.architect import ArchitectAgent
from core.limits import PromptError
from core.teaching.explain import explain
from core.validator import DeterministicValidator

SOURCE = Path(__file__).resolve().parents[3] / "frontend" / "src"
TEXT = (SOURCE / "examples.js").read_text(encoding="utf-8")
PROMPTS = [prompt for listed in re.findall(r"prompts: \[(.*?)\]", TEXT, re.S) for prompt in re.findall(r'"([^"]+)"', listed)]
REFUSED = [(json.loads(f'"{sentence}"'), json.loads(f'"{reason}"'))
           for sentence, reason in re.findall(r'sentence: "((?:[^"\\]|\\.)*)", reason: "((?:[^"\\]|\\.)*)"', TEXT)]

analyst = AnalystAgent(model_name="unused")
architect = ArchitectAgent(model_name="unused")


def test_the_examples_were_found():
    assert len(PROMPTS) >= 8


@pytest.mark.parametrize("prompt", PROMPTS)
def test_an_offered_example_gives_an_explained_machine(prompt):
    spec = analyst.analyze(prompt)
    dfa = architect.design(spec)
    assert DeterministicValidator().validate(dfa, spec)[0]
    assert len(dfa.states) <= 8, "an example should be small enough to follow"
    assert explain(spec, dfa)["language"]


def test_the_refusals_were_found():
    assert len(REFUSED) == 2


@pytest.mark.parametrize("sentence,reason", REFUSED)
def test_a_quoted_refusal_is_the_real_one(sentence, reason):
    with pytest.raises(PromptError) as refused:
        analyst.analyze(sentence)
    assert str(refused.value) == reason


def test_the_machine_on_the_front_page_is_the_one_the_app_builds():
    demo = json.loads((SOURCE / "demo.json").read_text(encoding="utf-8"))
    spec = analyst.analyze(demo["prompt"])
    built = architect.design(spec).model_dump()
    assert {key: built[key] for key in demo["dfa"]} == demo["dfa"]


@pytest.mark.parametrize("prompt", [
    "hexadecimal strings divisible by 4",
    "decimal strings divisible by 7",
])
def test_number_bases_up_to_sixteen_are_explained(prompt):
    spec = analyst.analyze(prompt)
    assert explain(spec, architect.design(spec))["states"]
