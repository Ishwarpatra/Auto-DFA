"""POST /generate."""
import logging
import time
import traceback
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError as PydanticValidationError

from core.repair import LLMConnectionError
from main import DFAGeneratorSystem
from web import work
from web.design import QueryRequest, design, get_system
from web.errors import IS_DEV
from web.security import limiter, verify_api_key
from web.work import json_bytes, json_response

logger = logging.getLogger(__name__)

router = APIRouter()


def _generate(system: DFAGeneratorSystem, prompt: str, request_id: str, t_start: float):
    spec, dfa_obj, timings = design(system, prompt, request_id)

    # 3. Validate against deterministic ground truth
    logger.info(f"[API][{request_id}] Step 3: Validating DFA...")
    t_phase = time.time()
    is_valid, error_msg = system.validator.validate(dfa_obj, spec)
    timings["validation_ms"] = round((time.time() - t_phase) * 1000, 1)

    total_ms = round((time.time() - t_start) * 1000, 1)
    logger.info(f"[API][{request_id}] Done in {total_ms}ms (valid={is_valid})")

    return json_bytes({
        "valid": is_valid,
        "message": error_msg if not is_valid else "DFA generated successfully",
        "dfa": dfa_obj.model_dump(),
        "spec": spec.model_dump(),
        "performance": {
            "total_ms": total_ms,
            **timings
        }
    })


@router.post("/generate", dependencies=[Depends(verify_api_key)])
@limiter.limit("10/minute")
async def generate_dfa(request: Request, query: QueryRequest):
    """
    Generate a DFA from a natural language description.
    
    Returns:
        - 200: DFA generated successfully
        - 400: Bad request (invalid prompt format)
        - 401: Unauthorized (invalid API key)
        - 429: Too many requests
        - 503: Service unavailable (Ollama not running)
        - 500: Internal server error
    """
    request_id = str(uuid.uuid4())[:8]
    t_start = time.time()
    logger.info(f"[API][{request_id}] Received request: '{query.prompt}'")
    
    # Get system instance (raises 503 if not available)
    system = get_system(request)
    
    try:
        return json_response(
            await work.compute_pool.run(_generate, system, query.prompt, request_id, t_start)
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
        
    except LLMConnectionError as e:
        # LLM/Ollama service errors
        logger.error(f"[API] Ollama connection error: {str(e)}")
        raise HTTPException(
            status_code=503,
            detail={
                "error": str(e),
                "error_type": "ServiceUnavailable",
                "hint": "The AI service (Ollama) is not reachable. Start it with 'ollama serve'."
            }
        )
        
    except PydanticValidationError as e:
        # Pydantic validation errors (bad input format)
        logger.error(f"[API] Validation error: {str(e)}")
        raise HTTPException(
            status_code=400,
            detail={
                "error": "Invalid request format",
                "error_type": "ValidationError",
                "hint": "Ensure your request body contains a valid 'prompt' field."
            }
        )
        
    except ConnectionError as e:
        # Network/connection errors
        logger.error(f"[API] Connection error: {str(e)}")
        raise HTTPException(
            status_code=503,
            detail={
                "error": "Failed to connect to required services",
                "error_type": "ConnectionError",
                "hint": "Check that all required services (Ollama) are running and accessible."
            }
        )
        
    except Exception as e:
        # Unexpected errors - log full traceback but don't expose internals to client
        logger.error(f"[API] Unexpected error: {str(e)}")
        logger.error(traceback.format_exc())
        # In production, hide raw exception detail to avoid information leakage
        client_msg = str(e) if IS_DEV else "An unexpected error occurred."
        raise HTTPException(
            status_code=500,
            detail={
                "error": f"Internal server error: {client_msg}",
                "error_type": "RuntimeError",
                "hint": "An unexpected error occurred. Check server logs for details."
            }
        )
