"""POST /oracle/verify: wraps core/oracle.py for production runtime monitoring."""
from typing import Annotated, List

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator, model_validator

from web import work
from web.limits import MAX_ORACLE_EXACT_LENGTH, MAX_ORACLE_PATTERN_LENGTH, MAX_ORACLE_STRING_LENGTH, \
    MAX_ORACLE_SYMBOLS, MAX_ORACLE_TEST_STRINGS
from web.security import limiter, verify_api_key
from web.work import json_bytes, json_response

router = APIRouter()


class OracleRequest(BaseModel):
    """Request model for oracle verification."""
    op_type: str = Field(max_length=32)
    pattern: str = Field(max_length=MAX_ORACLE_PATTERN_LENGTH)
    alphabet: List[Annotated[str, Field(min_length=1, max_length=1)]] = Field(
        default=["0", "1"], min_length=1, max_length=MAX_ORACLE_SYMBOLS
    )
    test_strings: List[Annotated[str, Field(max_length=MAX_ORACLE_STRING_LENGTH)]] = Field(
        default=[], max_length=MAX_ORACLE_TEST_STRINGS
    )

    @field_validator("op_type")
    @classmethod
    def validate_op_type(cls, v: str) -> str:
        allowed = {
            "STARTS_WITH", "NOT_STARTS_WITH", "ENDS_WITH", "NOT_ENDS_WITH",
            "CONTAINS", "NOT_CONTAINS", "EXACT_LENGTH", "DIVISIBLE_BY",
            "EVEN_COUNT", "ODD_COUNT", "NO_CONSECUTIVE",
        }
        if v.upper() not in allowed:
            raise ValueError(f"Invalid op_type: {v}. Allowed: {sorted(allowed)}")
        return v.upper()

    @model_validator(mode="after")
    def limit_exact_length(self):
        # The oracle builds example strings this long, so the number is a size too.
        if self.op_type == "EXACT_LENGTH":
            try:
                length = int(self.pattern)
            except ValueError:
                return self  # not a number: the oracle matches nothing
            if abs(length) > MAX_ORACLE_EXACT_LENGTH:
                raise ValueError(f"EXACT_LENGTH may be at most {MAX_ORACLE_EXACT_LENGTH}.")
        return self


@router.post("/oracle/verify", dependencies=[Depends(verify_api_key)])
@limiter.limit("30/minute")
async def oracle_verify(request: Request, body: OracleRequest):
    """
    Oracle truth verification endpoint.

    Verifies test strings against a given condition using the canonical Oracle,
    and optionally generates authoritative accept/reject examples.

    Use this for production runtime monitoring and DFA correctness assertions.
    """
    return json_response(await work.compute_pool.run(_verify_with_oracle, body))


def _verify_with_oracle(body: OracleRequest) -> bytes:
    from core.oracle import check_condition, get_oracle_strings

    # Classify provided test strings
    results = []
    for s in body.test_strings:
        satisfies = check_condition(s, body.op_type, body.pattern, body.alphabet)
        results.append({"string": s, "satisfies": satisfies})

    # Generate authoritative oracle strings
    accept_examples, reject_examples = get_oracle_strings(
        body.op_type, body.pattern, body.alphabet
    )

    return json_bytes({
        "op_type": body.op_type,
        "pattern": body.pattern,
        "alphabet": body.alphabet,
        "test_results": results,
        "oracle_accept_examples": accept_examples,
        "oracle_reject_examples": reject_examples,
    })
