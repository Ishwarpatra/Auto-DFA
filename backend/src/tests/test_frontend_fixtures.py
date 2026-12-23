"""
The browser tests (frontend/e2e) draw the DFAs in frontend/e2e/fixtures.json.
This keeps that file equal to what the backend really returns for each prompt,
so that those tests are never run against machines the app does not produce.

After a deliberate change to the builders, rewrite the file from backend/src:
    python tests/test_frontend_fixtures.py
"""
import json
import re
import sys
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1]
FIXTURES = SRC.parents[1] / "frontend" / "e2e" / "fixtures.json"

PROMPTS = [
    "all strings over {0,1}",
    "contains '01'",
    "even number of 1s",
    "starts with 'ab'",
    "divisible by 5",
    "divisible by 7",
    "divisible by 12",
    "number of 1s mod 10 = 3",
    "length is 5 and ends with 1",
    "length is 28",
    "contains 'abc'",
    "ternary strings divisible by 5",
    "hexadecimal strings divisible by 3",
    "even number of 0s and even number of 1s",
    "starts with 'a' or ends with 'b'",
    "over {h,e,l,o}, contains 'hello'",
    "over {c,o,m,p,i,l,e,r}, ends with 'compiler'",
    "divisible by 31",
    # machines the diagram still gets wrong (expected failures in the frontend tests)
    "contains 00 or divisible by 11",
    "length is divisible by 11 and number of 1s is even",
    "hexadecimal strings divisible by 2",
]


def current():
    """What the backend answers for each prompt, as /generate would send it."""
    from core.agents import AnalystAgent, ArchitectAgent
    from core.validator import DeterministicValidator

    analyst = AnalystAgent(model_name="test")
    with patch("diskcache.Cache") as cache_class:
        cache_class.return_value.get.return_value = None
        architect = ArchitectAgent(model_name="test")
        answers = {}
        for prompt in PROMPTS:
            spec = analyst.analyze(prompt)
            dfa = architect.design(spec)
            valid, _ = DeterministicValidator().validate(dfa, spec)
            body = dfa.model_dump()
            del body["reasoning"]  # free text, not drawn
            answers[prompt] = {"valid": valid, "dfa": body}
    return answers


def test_the_browser_fixtures_are_what_the_backend_returns():
    assert json.loads(FIXTURES.read_text(encoding="utf-8")) == current()


def test_every_quick_example_in_the_app_is_answered():
    app = (FIXTURES.parents[1] / "src" / "App.jsx").read_text(encoding="utf-8")
    block = re.search(r"EXAMPLE_PROMPTS = \[(.*?)\];", app, re.S)
    assert block, "the list of examples has moved"
    examples = re.findall(r'"([^"]+)"', block[1])
    assert len(examples) >= 3

    from core.prompt_parser import parse_prompt

    for example in examples:
        parse_prompt(example)  # raises if the app offers a prompt it cannot take


if __name__ == "__main__":
    sys.path.insert(0, str(SRC))
    FIXTURES.write_text(json.dumps(current(), indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {FIXTURES}")
