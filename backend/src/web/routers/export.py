"""POST /export/json and /export/dot."""
import json
from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.responses import Response

from core.repair import LLMConnectionError
from main import DFAGeneratorSystem
from web import work
from web.design import QueryRequest, design, get_system
from web.errors import IS_DEV
from web.security import limiter, verify_api_key

router = APIRouter()


def _design_for_export(system: DFAGeneratorSystem, prompt: str):
    """Like design, but a DFA the validator rejects is not handed out."""
    spec, dfa_obj, _ = design(system, prompt)
    is_valid, error_msg = system.validator.validate(dfa_obj, spec)
    if not is_valid:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "The generated automaton failed validation, so it was not exported.",
                "error_type": "DFAValidationError",
                "hint": str(error_msg)
            }
        )
    return spec, dfa_obj


def _export_json_content(system: DFAGeneratorSystem, prompt: str) -> bytes:
    spec, dfa_obj = _design_for_export(system, prompt)
    return json.dumps({
        "valid": True,
        "dfa": dfa_obj.model_dump(),
        "spec": spec.model_dump()
    }, indent=2).encode("utf-8")


def _export_dot_content(system: DFAGeneratorSystem, prompt: str) -> bytes:
    _, dfa_obj = _design_for_export(system, prompt)

    # Build DOT string
    dfa_data = dfa_obj.model_dump()
    lines = ["digraph DFA {", "  rankdir=LR;", "  node [shape=circle];"]

    # Accept states get double circle
    for state in dfa_data.get("accept_states", []):
        lines.append(f'  "{state}" [shape=doublecircle];')

    # Start arrow
    start = dfa_data.get("start_state", "q0")
    lines.append(f'  __start__ [shape=point];')
    lines.append(f'  __start__ -> "{start}";')

    # Transitions
    for src, trans in dfa_data.get("transitions", {}).items():
        # Group by destination
        dest_symbols: Dict[str, List[str]] = {}
        for symbol, dest in trans.items():
            dest_symbols.setdefault(dest, []).append(symbol)
        for dest, symbols in dest_symbols.items():
            label = ",".join(symbols)
            lines.append(f'  "{src}" -> "{dest}" [label="{label}"];')

    lines.append("}")
    return "\n".join(lines).encode("utf-8")


@router.post("/export/json", dependencies=[Depends(verify_api_key)])
@limiter.limit("30/minute")
async def export_json(request: Request, query: QueryRequest):
    """
    Generate and return DFA as downloadable JSON.
    Same as /generate but returns a file attachment.
    """
    system = get_system(request)
    try:
        content = await work.compute_pool.run(_export_json_content, system, query.prompt)
        return Response(
            content=content,
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=dfa_export.json"}
        )
    except HTTPException:
        raise
    except LLMConnectionError as e:
        raise HTTPException(status_code=503, detail={"error": str(e), "error_type": "ServiceUnavailable"})
    except Exception as e:
        client_msg = str(e) if IS_DEV else "Export failed."
        raise HTTPException(status_code=500, detail={"error": client_msg, "error_type": "RuntimeError"})


@router.post("/export/dot", dependencies=[Depends(verify_api_key)])
@limiter.limit("30/minute")
async def export_dot(request: Request, query: QueryRequest):
    """
    Generate DFA and return as Graphviz DOT format.
    """
    system = get_system(request)
    try:
        dot_content = await work.compute_pool.run(_export_dot_content, system, query.prompt)
        return Response(
            content=dot_content,
            media_type="text/vnd.graphviz",
            headers={"Content-Disposition": "attachment; filename=dfa_export.dot"}
        )
    except HTTPException:
        raise
    except LLMConnectionError as e:
        raise HTTPException(status_code=503, detail={"error": str(e), "error_type": "ServiceUnavailable"})
    except Exception as e:
        client_msg = str(e) if IS_DEV else "Export failed."
        raise HTTPException(status_code=500, detail={"error": client_msg, "error_type": "RuntimeError"})
