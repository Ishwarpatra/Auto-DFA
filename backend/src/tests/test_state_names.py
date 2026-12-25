"""A machine made from two conditions is named like any other, not after the pair it came from."""
import pytest

from core.architect import ArchitectAgent
from core.prompt_parser import parse_prompt


@pytest.mark.parametrize("prompt", [
    "starts with 1 and ends with 0",
    "contains 00 or ends with 11",
    "even number of 0s and odd number of 1s",
    "starts with 000 and ends with 1, or starts with 111 and ends with 0",
    "do not contain 00 or 11",
])
def test_the_start_state_of_a_combined_machine_is_q0(prompt):
    dfa = ArchitectAgent(model_name="test").design(parse_prompt(prompt))
    assert dfa.start_state == "q0"
    assert not any("|" in state for state in dfa.states)
