"""
POST /machines/...: run and convert the machine types other than the DFA.

The request and response formats are in docs/machine_formats.md. No model is
involved, the user supplies the machine, and no answer says it is `valid`.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.responses import Response

from core.machines import NFA, ConversionError, MachineError, regex_to_nfa, subset_construction
from core.machines.limits import MAX_WORD_LENGTH
from core.machines.regex import MAX_REGEX_LENGTH
from web import work
from web.errors import rejected_prompt
from web.security import limiter, verify_api_key
from web.work import json_bytes, json_response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/machines", dependencies=[Depends(verify_api_key)])

# Small work and no AI, so a whole class behind one address is not blocked.
rate_limit = limiter.shared_limit("120/minute", scope="machines")


class NFARun(BaseModel):
    nfa: NFA
    word: str = Field(max_length=MAX_WORD_LENGTH)


class NFAInput(BaseModel):
    nfa: NFA


class RegexInput(BaseModel):
    regex: str = Field(max_length=MAX_REGEX_LENGTH)


async def _answer(worker, body: BaseModel) -> Response:
    """Run the worker off the event loop and turn its refusals into HTTP errors."""
    try:
        return json_response(await work.compute_pool.run(worker, body))
    except MachineError as e:
        raise rejected_prompt(e, "The limits and formats are in docs/machine_formats.md.")
    except ConversionError as e:
        logger.error(f"[API] {worker.__name__}: {e}")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "The conversion failed its own check, so no result is shown.",
                "error_type": "ConversionError",
                "hint": "This is a bug in the server. Please report the input you used."
            }
        )


def _nfa_run(body: NFARun) -> bytes:
    return json_bytes(body.nfa.run(body.word))


def _nfa_to_dfa(body: NFAInput) -> bytes:
    result = subset_construction(body.nfa)
    return json_bytes({**result, "dfa": result["dfa"].model_dump()})


def _regex_to_nfa(body: RegexInput) -> bytes:
    result = regex_to_nfa(body.regex)
    return json_bytes({**result, "nfa": result["nfa"].model_dump()})


@router.post("/nfa/run")
@rate_limit
async def nfa_run(request: Request, body: NFARun):
    """Run an NFA on a word: the outcome, an accepting path and the active states."""
    return await _answer(_nfa_run, body)


@router.post("/nfa/to-dfa")
@rate_limit
async def nfa_to_dfa(request: Request, body: NFAInput):
    """Subset construction, with every step."""
    return await _answer(_nfa_to_dfa, body)


@router.post("/regex/to-nfa")
@rate_limit
async def regex_to_nfa_endpoint(request: Request, body: RegexInput):
    """Thompson's construction, with every step and how the expression was read."""
    return await _answer(_regex_to_nfa, body)
