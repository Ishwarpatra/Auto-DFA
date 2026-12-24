"""
/teaching: syllabi, lessons, exercises, marking, explanations and minimisation steps.

Nothing about a student is received or stored. The limits are counted per network
address, so they leave room for a class of 80 behind one school connection.
"""
import logging
from typing import Annotated, Any, Callable, Dict, List, Literal, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError as PydanticValidationError, field_validator

from core.models import DFA
from core.teaching import content
from core.teaching.explain import Unexplained, explain
from core.teaching.minimise import MAX_STATES, minimise_steps
from main import DFAGeneratorSystem
from web import work
from web.design import QueryRequest, design, get_system
from web.errors import rejected_prompt
from web.security import limiter, verify_api_key
from web.work import json_bytes, json_response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/teaching")

READ_LIMIT = "600/minute"
MARK_LIMIT = "600/minute"
# These build or analyse a machine chosen by the caller, so they cost more.
COMPUTE_LIMIT = "120/minute"

Level = Literal["beginner", "exam"]
Name = Annotated[str, Field(min_length=1, max_length=40)]
Symbol = Annotated[str, Field(min_length=1, max_length=1)]
Arrows = Annotated[Dict[Name, Name], Field(max_length=36)]


# A submitted answer: a DFA arrow names one state, an NFA arrow a list, and "" is epsilon.
Label = Annotated[str, Field(max_length=40)]
Targets = Annotated[List[Name], Field(max_length=MAX_STATES)]
MarkedArrows = Annotated[Dict[Label, Union[Name, Targets]], Field(max_length=37)]


class Answer(BaseModel):
    states: List[Name] = Field(max_length=MAX_STATES)
    start_state: Name
    accept_states: List[Name] = Field(max_length=MAX_STATES)
    transitions: Dict[Name, Arrows] = Field(max_length=MAX_STATES)

    @field_validator("transitions", mode="before")
    @classmethod
    def short_keys(cls, value: Any) -> Any:
        # A 422 names the keys it rejects, so an oversized one is refused here, unnamed.
        if isinstance(value, dict):
            rows = [row for row in value.values() if isinstance(row, dict)]
            if any(len(key) > 40 for mapping in [value, *rows] for key in mapping):
                raise ValueError("A state name or symbol has at most 40 characters.")
        return value


class MarkedAnswer(Answer):
    transitions: Dict[Name, MarkedArrows] = Field(max_length=MAX_STATES)  # type: ignore[assignment]


class MarkRequest(BaseModel):
    exercise_id: Name
    machine: MarkedAnswer


class Machine(Answer):
    alphabet: List[Symbol] = Field(min_length=1, max_length=10)


class MinimiseRequest(BaseModel):
    machine: Machine


class ExplainRequest(QueryRequest):
    level: Level = "beginner"


def _serve(func: Callable[..., Any], *args: Any) -> bytes:
    try:
        return json_bytes(func(*args))
    except content.NotFound:
        raise HTTPException(status_code=404, detail={"error": "Not found.", "error_type": "NotFound"}) from None


def _quick(func: Callable[..., Any], *args: Any):
    """
    For work of a few milliseconds. The plain "def" endpoints using it run on the
    server's threads, where a whole class asking at once is queued, not refused.
    """
    return json_response(_serve(func, *args))


async def _slow(func: Callable[..., Any], *args: Any):
    return json_response(await work.compute_pool.run(_serve, func, *args))


@router.get("/syllabi")
@limiter.limit(READ_LIMIT)
def list_syllabi(request: Request):
    return _quick(content.syllabi)


@router.get("/syllabi/{identifier}")
@limiter.limit(READ_LIMIT)
def get_syllabus(request: Request, identifier: str):
    return _quick(content.syllabus, identifier)


@router.get("/topics")
@limiter.limit(READ_LIMIT)
def list_topics(request: Request):
    return _quick(content.topics)


@router.get("/lessons")
@limiter.limit(READ_LIMIT)
def list_lessons(request: Request):
    return _quick(content.lessons)


@router.get("/lessons/{identifier}")
@limiter.limit(READ_LIMIT)
def get_lesson(request: Request, identifier: str, level: Level = "beginner"):
    return _quick(content.lesson, identifier, level)


@router.get("/exercises")
@limiter.limit(READ_LIMIT)
def list_exercises(request: Request, topic: Optional[str] = None):
    return _quick(content.exercises, topic)


@router.post("/mark", dependencies=[Depends(verify_api_key)])
@limiter.limit(MARK_LIMIT)
def mark_answer(request: Request, body: MarkRequest):
    """Mark a machine against an exercise, by exact equivalence."""
    return _quick(content.mark, body.exercise_id, body.machine.model_dump())


def _explain(system: DFAGeneratorSystem, prompt: str, level: str) -> Dict[str, Any]:
    spec, dfa, _ = design(system, prompt, "explain")
    try:
        explanation = explain(spec, dfa, level)
    except Unexplained as error:
        raise HTTPException(status_code=422, detail={"error": str(error), "error_type": "Unexplained"}) from None
    return {"language": explanation["language"], "dfa": dfa.model_dump(), "explanation": explanation}


@router.post("/explain", dependencies=[Depends(verify_api_key)])
@limiter.limit(COMPUTE_LIMIT)
async def explain_prompt(request: Request, body: ExplainRequest):
    """The DFA for a sentence with its explanation. Only a checked DFA is explained."""
    system = get_system(request)
    return await _slow(_explain, system, body.prompt, body.level)


def _minimise(machine: Machine) -> Dict[str, Any]:
    try:
        if len(set(machine.states)) != len(machine.states):
            raise ValueError("Two states have the same name.")
        return minimise_steps(DFA(**machine.model_dump()))
    except ValueError as error:
        if isinstance(error, PydanticValidationError):
            error = ValueError("This is not a machine: check the start state and the arrows.")
        raise rejected_prompt(error, "Check the states, the start state and the arrows.") from None


@router.post("/minimise", dependencies=[Depends(verify_api_key)])
@limiter.limit(COMPUTE_LIMIT)
async def minimise_machine(request: Request, body: MinimiseRequest):
    """The table-filling steps for a machine."""
    return await _slow(_minimise, body.machine)
