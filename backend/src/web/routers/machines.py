"""
POST /machines/...: run and convert the machine types other than the DFA.

The request and response formats are in docs/machine_formats.md. No model is
involved, the user supplies the machine, and no answer says it is `valid`.
"""
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.responses import Response

from core.machines import (
    CFG, NFA, PDA, ConversionError, MachineError, TuringMachine,
    cfg_to_pda, minimal_nfa, regex_to_nfa, subset_construction,
)
from core.machines.limits import MAX_WORD_LENGTH
from core.machines.pda import AcceptBy
from core.machines.regex import MAX_REGEX_LENGTH
from web import work
from web.errors import rejected_prompt
from web.security import limiter, verify_api_key
from web.work import json_bytes, json_response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/machines", dependencies=[Depends(verify_api_key)])

# Small work and no AI, so a whole class behind one address is not blocked.
rate_limit = limiter.shared_limit("120/minute", scope="machines")


class Body(BaseModel):
    # An unknown field is refused: a misspelt option would otherwise be silently ignored.
    model_config = ConfigDict(extra="forbid")


class NFARun(Body):
    nfa: NFA
    word: str = Field(max_length=MAX_WORD_LENGTH)


class NFAInput(Body):
    nfa: NFA


class RegexInput(Body):
    regex: str = Field(max_length=MAX_REGEX_LENGTH)


class CFGRun(Body):
    cfg: CFG
    word: str = Field(max_length=MAX_WORD_LENGTH)


class CFGInput(Body):
    cfg: CFG
    accept_by: AcceptBy = "final_state"


class PDARun(Body):
    pda: PDA
    word: str = Field(max_length=MAX_WORD_LENGTH)


class TMRun(Body):
    tm: TuringMachine
    word: str = Field(max_length=MAX_WORD_LENGTH)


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


def _nfa_minimise(body: NFAInput) -> bytes:
    result = minimal_nfa(body.nfa)
    return json_bytes({**result, "nfa": result["nfa"].model_dump()})


def _regex_to_nfa(body: RegexInput) -> bytes:
    result = regex_to_nfa(body.regex)
    return json_bytes({**result, "nfa": result["nfa"].model_dump()})


def _cfg_run(body: CFGRun) -> bytes:
    return json_bytes(body.cfg.run(body.word))


def _cfg_to_pda(body: CFGInput) -> bytes:
    result = cfg_to_pda(body.cfg, body.accept_by)
    return json_bytes({**result, "pda": result["pda"].model_dump()})


def _pda_run(body: PDARun) -> bytes:
    return json_bytes(body.pda.run(body.word))


def _tm_run(body: TMRun) -> bytes:
    return json_bytes(body.tm.run(body.word))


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


@router.post("/nfa/minimise")
@rate_limit
async def nfa_minimise(request: Request, body: NFAInput):
    """An NFA with the fewest possible states for the same language."""
    return await _answer(_nfa_minimise, body)


@router.post("/regex/to-nfa")
@rate_limit
async def regex_to_nfa_endpoint(request: Request, body: RegexInput):
    """Thompson's construction, with every step and how the expression was read."""
    return await _answer(_regex_to_nfa, body)


@router.post("/cfg/run")
@rate_limit
async def cfg_run(request: Request, body: CFGRun):
    """Whether a grammar generates a word, with a parse tree."""
    return await _answer(_cfg_run, body)


@router.post("/cfg/to-pda")
@rate_limit
async def cfg_to_pda_endpoint(request: Request, body: CFGInput):
    """The top-down pushdown automaton of a grammar."""
    return await _answer(_cfg_to_pda, body)


@router.post("/pda/run")
@rate_limit
async def pda_run(request: Request, body: PDARun):
    """Run a pushdown automaton on a word: accepted, rejected or undecided."""
    return await _answer(_pda_run, body)


@router.post("/tm/run")
@rate_limit
async def tm_run(request: Request, body: TMRun):
    """Run a Turing machine on a word: accepted, rejected, loops or undecided."""
    return await _answer(_tm_run, body)
