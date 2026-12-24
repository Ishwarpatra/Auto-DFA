"""
From a picture of a state diagram to a DFA.

POST /reverse-engineer reads the picture. POST /reverse-engineer/confirm takes
the machine the user has checked and computes its grammar and example strings.
"""
import base64
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from core import GrammarBuilder, VisionAgent
from core.diagram_reading import (
    DiagramRefused,
    check_machine,
    example_strings,
    image_type,
    missing_arrows,
)
from core.vision import ReaderUnavailable
from web import work
from web.limits import MAX_IMAGE_SIZE_BYTES
from web.security import limiter, verify_api_key
from web.work import json_response

logger = logging.getLogger(__name__)

router = APIRouter()


class ReverseEngineerResponse(BaseModel):
    success: bool
    valid: bool = False  # always: the program never checks a machine against a picture
    status: str  # "needs_confirmation" or "confirmed_by_user"
    dfa: Dict[str, Any]
    problems: List[Dict[str, str]]
    grammar: Optional[Dict[str, List[str]]] = None
    grammar_formatted: Optional[str] = None
    examples: Optional[Dict[str, List[str]]] = None
    message: str


class EditedMachine(BaseModel):
    states: List[str]
    alphabet: List[str]
    start_state: str
    accept_states: List[str]
    transitions: Dict[str, Dict[str, str]]


class ConfirmRequest(BaseModel):
    dfa: EditedMachine


ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}

UNCONFIRMED = (
    "Read by AI and not compared with the image. Check every state and arrow against "
    "your picture, correct what is wrong, then confirm."
)
CONFIRMED = (
    "The grammar and examples are computed from the machine you confirmed. "
    "The program did not compare it with any picture."
)


def _read_diagram(base64_img: str, mime_type: str) -> bytes:
    """Ask the model and build the DFA. Blocking: call through vision_pool."""
    dfa = VisionAgent().process_image(base64_img, mime_type)
    return ReverseEngineerResponse(
        success=True,
        status="needs_confirmation",
        dfa=dfa.model_dump(),
        problems=missing_arrows(dfa),
        message=UNCONFIRMED,
    ).model_dump_json().encode("utf-8")


def _confirm(edited: EditedMachine) -> bytes:
    """Grammar and example strings for a confirmed machine. No model is involved."""
    dfa = check_machine(**edited.model_dump())
    grammar = GrammarBuilder.build_from_dfa(dfa)
    return ReverseEngineerResponse(
        success=True,
        status="confirmed_by_user",
        dfa=dfa.model_dump(),
        problems=missing_arrows(dfa),
        grammar=grammar,
        grammar_formatted=GrammarBuilder.format_grammar(grammar),
        examples=example_strings(dfa),
        message=CONFIRMED,
    ).model_dump_json().encode("utf-8")


def _refused(refusal: DiagramRefused) -> HTTPException:
    return HTTPException(
        status_code=422,
        detail={"error": str(refusal), "error_type": "DFAValidationError", "problems": refusal.problems}
    )


@router.post("/reverse-engineer", response_model=ReverseEngineerResponse, dependencies=[Depends(verify_api_key)])
@limiter.limit("10/minute")
async def reverse_engineer_dfa(request: Request, file: UploadFile = File(...)):
    """
    Read a DFA from an uploaded state diagram image.

    A vision model lists what is drawn and code builds the DFA from that list.
    The result is unconfirmed: send it, corrected, to /reverse-engineer/confirm.
    """
    if not file:
        raise HTTPException(
            status_code=400,
            detail={"error": "No file uploaded", "error_type": "ValidationError"}
        )

    # Validate Content-Type
    content_type = (file.content_type or "").lower()
    if content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail={
                "error": f"Unsupported image type: '{content_type}'. Allowed types: PNG, JPEG, WEBP.",
                "error_type": "InvalidFileType"
            }
        )

    try:
        # Read file bytes into memory
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(
                status_code=400,
                detail={"error": "Uploaded image file is empty.", "error_type": "EmptyFile"}
            )
        if len(file_bytes) > MAX_IMAGE_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail={"error": "Image file exceeds maximum allowed size of 10MB.", "error_type": "PayloadTooLarge"}
            )

        # The declared type is only the sender's word; the bytes decide.
        mime_type = image_type(file_bytes)
        if mime_type is None:
            raise HTTPException(
                status_code=400,
                detail={"error": "The file is not a PNG, JPEG or WEBP picture.", "error_type": "InvalidFileType"}
            )

        # Convert to base64
        base64_img = base64.b64encode(file_bytes).decode("utf-8")

        return json_response(await work.vision_pool.run(_read_diagram, base64_img, mime_type))

    except HTTPException:
        raise
    # Fixed messages only: error text can carry a provider's account details.
    except ReaderUnavailable as error:
        logger.warning(f"[API] No diagram reader: {error}")
        raise HTTPException(
            status_code=503,
            detail={"error": "Reading pictures is not available at the moment.", "error_type": "ServiceUnavailable"}
        )
    except DiagramRefused as refusal:
        raise _refused(refusal)
    except ValueError as error:
        logger.warning(f"[API] Reverse engineering validation failed: {error}")
        raise HTTPException(
            status_code=422,
            detail={"error": "The diagram could not be read.", "error_type": "DFAValidationError"}
        )
    except Exception:
        logger.exception("[API] Reverse engineering failed")
        raise HTTPException(
            status_code=500,
            detail={"error": "Failed to reverse engineer DFA diagram.", "error_type": "RuntimeError"}
        )


@router.post("/reverse-engineer/confirm", response_model=ReverseEngineerResponse,
             dependencies=[Depends(verify_api_key)])
@limiter.limit("30/minute")
async def confirm_diagram(request: Request, body: ConfirmRequest):
    """Grammar and example strings for the machine the user has checked. No model is used."""
    try:
        return json_response(await work.compute_pool.run(_confirm, body.dfa))
    except DiagramRefused as refusal:
        raise _refused(refusal)
