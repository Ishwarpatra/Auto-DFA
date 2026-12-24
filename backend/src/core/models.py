from __future__ import annotations

from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict

from .machines.dfa import DFA  # noqa: F401  (imported from here everywhere)

# The LogicSpec model. The DFA model is in machines/dfa.py.
# - Natural-language parsing lives in prompt_parser.py.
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
