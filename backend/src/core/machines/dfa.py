"""The deterministic finite automaton."""
from typing import Any, Dict, Iterator, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, model_validator

from .base import simulate


class DFA(BaseModel):
    reasoning: Optional[str] = ""
    states: List[str]
    alphabet: List[str]
    transitions: Dict[str, Dict[str, str]]
    start_state: str
    accept_states: List[str]

    model_config = ConfigDict()

    @model_validator(mode="after")
    def validate_integrity(self):
        if self.start_state not in self.states:
            raise ValueError("Empty or invalid start_state")
        return self

    # --- the Machine interface (machines/base.py): a configuration is (state, position) ---

    def start(self, word: str) -> Tuple[str, int]:
        return self.start_state, 0

    def moves(self, config: Tuple[str, int], word: str) -> Iterator[Tuple[str, int]]:
        state, position = config
        if position < len(word) and word[position] in self.alphabet:
            following = self.transitions.get(state, {}).get(word[position])
            if following is not None:
                yield following, position + 1

    def is_accepting(self, config: Tuple[str, int], word: str) -> bool:
        state, position = config
        return position == len(word) and state in self.accept_states

    def accepts(self, input_string: str) -> bool:
        """
        Simulate the DFA on the given input string.

        Returns True if the string is accepted (ends in an accept state),
        False if rejected or if any character causes a crash (missing transition).

        This is the core method for Black Box testing - it only uses the DFA's
        structure, not any external specification.
        """
        # One configuration per symbol read, so this limit is never the reason to stop.
        return simulate(self, input_string, max_configurations=len(input_string) + 1) is True
    
    def simulate_with_trace(self, input_string: str) -> dict:
        """
        Simulate the DFA with a full trace for debugging purposes.
        
        Returns a dictionary with:
        - accepted: bool
        - trace: list of (state, char, next_state) tuples
        - final_state: the ending state (or None if crashed)
        - crash_reason: reason for crash if any
        """
        trace: List[Tuple[str, str, str]] = []
        current_state = self.start_state
        
        for i, char in enumerate(input_string):
            if char not in self.alphabet:
                return {
                    "accepted": False,
                    "trace": trace,
                    "final_state": None,
                    "crash_reason": f"Invalid character '{char}' at position {i}"
                }
            
            if current_state not in self.transitions:
                return {
                    "accepted": False,
                    "trace": trace,
                    "final_state": None,
                    "crash_reason": f"No transitions from state '{current_state}'"
                }
            
            if char not in self.transitions[current_state]:
                return {
                    "accepted": False,
                    "trace": trace,
                    "final_state": None,
                    "crash_reason": f"No transition for '{char}' from state '{current_state}'"
                }
            
            next_state = self.transitions[current_state][char]
            trace.append((current_state, char, next_state))
            current_state = next_state
        
        return {
            "accepted": current_state in self.accept_states,
            "trace": trace,
            "final_state": current_state,
            "crash_reason": None
        }

    def model_dump(self) -> Dict[str, Any]:  # type: ignore[override]
        return {
            "states": self.states,
            "alphabet": self.alphabet,
            "transitions": self.transitions,
            "start_state": self.start_state,
            "accept_states": self.accept_states,
            "reasoning": self.reasoning,
        }
