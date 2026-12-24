"""A prompt on its way to a DFA: the request model and the steps every endpoint shares."""
import logging
import re
import time

from fastapi import HTTPException, Request
from pydantic import BaseModel, field_validator

from core.repair import LLMConnectionError
from main import DFAGeneratorSystem
from web.errors import rejected_prompt

logger = logging.getLogger(__name__)


# --- Input Sanitization Constants ---
MAX_PROMPT_LENGTH = 500
# Regex patterns for prompt injection hardening
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# LLM role-override tokens common in Ollama/Llama/Qwen/Mistral model formats
_INJECTION_TOKEN_RE = re.compile(
    r"<\|im_start\|>|<\|im_end\|>|\[INST\]|\[/INST\]|<s>|</s>"
    r"|<<SYS>>|<</SYS>>|\[SYSTEM\]|\[USER\]|\[ASSISTANT\]",
    re.IGNORECASE
)


# --- Request model ---

class QueryRequest(BaseModel):
    prompt: str

    @field_validator("prompt", mode="before")
    @classmethod
    def sanitize_prompt(cls, v: str) -> str:
        if not isinstance(v, str):
            raise ValueError("Prompt must be a string.")
        v = v.strip()
        if not v:
            raise ValueError("Prompt cannot be empty.")
        if len(v) > MAX_PROMPT_LENGTH:
            raise ValueError(f"Prompt exceeds maximum length of {MAX_PROMPT_LENGTH} characters.")
        # Strip C0 control characters
        v = _CONTROL_CHAR_RE.sub("", v)
        # Collapse injection-style blank-line padding (>2 consecutive newlines -> 2)
        v = re.sub(r"\n{3,}", "\n\n", v)
        # Strip LLM role-override tokens that could hijack the system prompt
        v = _INJECTION_TOKEN_RE.sub("", v).strip()
        return v


def get_system(request: Request) -> DFAGeneratorSystem:
    """
    Dependency function to get the system instance from app.state.
    Raises appropriate HTTP exceptions if system is not available.
    """
    if not hasattr(request.app.state, 'system') or request.app.state.system is None:
        error_msg = getattr(request.app.state, 'system_error', 'Unknown initialization error')
        raise HTTPException(
            status_code=503,
            detail={
                "error": "System not initialized",
                "error_type": "ServiceUnavailable",
                "hint": f"The server did not start properly. Init error: {error_msg}"
            }
        )
    return request.app.state.system


def design(system: DFAGeneratorSystem, prompt: str, request_id: str = "export"):
    """Turn a prompt into (spec, dfa, timings). Blocking: call through compute_pool."""
    timings = {}
    try:
        prompt.encode("utf-8")
    except UnicodeEncodeError:
        # Half of a surrogate pair: no answer or error message could be sent back with it.
        raise rejected_prompt(ValueError("The text has a broken character in it."), "Type it again.") from None

    # 1. Analyze user prompt into a LogicSpec
    logger.info(f"[API][{request_id}] Step 1: Analyzing prompt...")
    t_phase = time.time()
    try:
        spec = system.analyst.analyze(prompt)
    except ValueError as e:
        # Invalid prompt format
        raise rejected_prompt(
            e, "Check your prompt format. Use patterns like: 'ends with a', 'contains 01', 'divisible by 3'"
        )
    timings["analysis_ms"] = round((time.time() - t_phase) * 1000, 1)

    logger.info(f"[API][{request_id}] Analysis complete: {spec.logic_type} -> {spec.target}")

    # 2. Architect the DFA structure
    logger.info(f"[API][{request_id}] Step 2: Designing DFA...")
    t_phase = time.time()
    try:
        dfa_obj = system.architect.design(spec)
    except LLMConnectionError as e:
        raise HTTPException(
            status_code=503,
            detail={
                "error": str(e),
                "error_type": "ServiceUnavailable",
                "hint": "Try again. If it keeps happening, check the server log."
            }
        )
    except ValueError as e:
        # Usually means specification too complex
        raise rejected_prompt(
            e, "Try simplifying your request. Complex compound conditions may exceed resource limits."
        )
    timings["architecture_ms"] = round((time.time() - t_phase) * 1000, 1)

    logger.info(f"[API][{request_id}] DFA designed with {len(dfa_obj.states)} states")
    return spec, dfa_obj, timings
