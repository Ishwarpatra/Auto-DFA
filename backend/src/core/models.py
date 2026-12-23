from __future__ import annotations

from typing import List, Dict, Optional, Any
from pydantic import BaseModel, Field, model_validator, ConfigDict

# Improved LogicSpec and DFA models.
# - Natural-language parsing lives in prompt_parser.py.
# - Pydantic V2 model_validator used instead of deprecated V1 @validator.
# - Uses future annotations to avoid update_forward_refs deprecation.

class LogicSpec(BaseModel):
    logic_type: str
    target: Optional[str] = None
    alphabet: List[str] = Field(default_factory=lambda: ["0", "1"])
    children: List["LogicSpec"] = Field(default_factory=list)
    reasoning: Optional[str] = None

    # True when the spec was not read by the strict parser (a language model
    # proposed it). Such a spec is never reported as verified.
    unverified: bool = False

    # Pydantic V2 model configuration
    model_config = ConfigDict(arbitrary_types_allowed=True)

    @classmethod
    def from_prompt(cls, user_prompt: str) -> Optional["LogicSpec"]:
        """
        Parse a request that states a single condition.

        Returns None when the request is composite, is not fully understood or
        cannot be answered. Use parse_prompt() to get the reason.
        """
        # Imported here to avoid a circular import
        from .prompt_parser import PromptError, parse_prompt

        try:
            spec = parse_prompt(user_prompt)
        except PromptError:
            return None
        return None if spec.logic_type in ("AND", "OR") else spec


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

    def accepts(self, input_string: str) -> bool:
        """
        Simulate the DFA on the given input string.
        
        Returns True if the string is accepted (ends in an accept state),
        False if rejected or if any character causes a crash (missing transition).
        
        This is the core method for Black Box testing - it only uses the DFA's
        structure, not any external specification.
        """
        current_state = self.start_state
        
        for char in input_string:
            # Check if character is in alphabet
            if char not in self.alphabet:
                return False  # Invalid character, reject
            
            # Check for valid transition
            if current_state not in self.transitions:
                return False  # No transitions from current state, crash
            
            if char not in self.transitions[current_state]:
                return False  # No transition for this character, crash
            
            current_state = self.transitions[current_state][char]
        
        return current_state in self.accept_states
    
    def simulate_with_trace(self, input_string: str) -> dict:
        """
        Simulate the DFA with a full trace for debugging purposes.
        
        Returns a dictionary with:
        - accepted: bool
        - trace: list of (state, char, next_state) tuples
        - final_state: the ending state (or None if crashed)
        - crash_reason: reason for crash if any
        """
        trace = []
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

    def model_dump(self) -> Dict[str, Any]:
        return {
            "states": self.states,
            "alphabet": self.alphabet,
            "transitions": self.transitions,
            "start_state": self.start_state,
            "accept_states": self.accept_states,
            "reasoning": self.reasoning,
        }