"""POST /reverse-engineer: from a picture of a state diagram to a DFA and a description."""
import base64
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from core import DescriberAgent, GrammarBuilder, VisionAgent
from core.diagram_reading import DiagramRefused, image_type, missing_arrows
from core.vision import ReaderUnavailable
from web import work
from web.limits import MAX_IMAGE_SIZE_BYTES
from web.security import limiter, verify_api_key
from web.work import json_response

logger = logging.getLogger(__name__)

router = APIRouter()


class ReverseEngineerResponse(BaseModel):
    success: bool
    dfa: Optional[Dict[str, Any]] = None
    problems: List[Dict[str, str]] = []
    grammar: Optional[Dict[str, List[str]]] = None
    grammar_formatted: Optional[str] = None
    description: Optional[str] = None
    valid: bool = False
    message: Optional[str] = None
    error: Optional[str] = None


ALLOWED_IMAGE_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}


def _read_diagram(base64_img: str, mime_type: str) -> bytes:
    """The three phases of /reverse-engineer. Blocking: call through vision_pool."""
    # Step 1: VisionAgent perception
    vision_agent = VisionAgent()
    dfa_obj = vision_agent.process_image(base64_img, mime_type)

    # Step 2: GrammarBuilder mathematical formalization
    grammar = GrammarBuilder.build_from_dfa(dfa_obj)
    grammar_formatted = GrammarBuilder.format_grammar(grammar)

    # Step 3: DescriberAgent translation
    describer_agent = DescriberAgent()
    description = describer_agent.describe(dfa_obj, grammar)

    return ReverseEngineerResponse(
        success=True,
        dfa=dfa_obj.model_dump(),
        problems=missing_arrows(dfa_obj),
        grammar=grammar,
        grammar_formatted=grammar_formatted,
        description=description,
        # A well-formed machine is not necessarily the one in the picture.
        valid=False,
        message="The structure was checked, but the automaton was not compared with the image."
    ).model_dump_json().encode("utf-8")


@router.post("/reverse-engineer", response_model=ReverseEngineerResponse, dependencies=[Depends(verify_api_key)])
@limiter.limit("10/minute")
async def reverse_engineer_dfa(request: Request, file: UploadFile = File(...)):
    """
    Reverse Engineer a DFA from an uploaded state diagram image.

    3-Phase Neuro-Symbolic Pipeline:
    1. Perception (AI): VisionAgent parses image -> strict DFA model + DeterministicValidator.
    2. Formalization (Deterministic Math): GrammarBuilder computes Right-Linear Regular Grammar.
    3. Translation (AI): DescriberAgent translates DFA + Grammar into a natural language sentence.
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
        raise HTTPException(
            status_code=422,
            detail={"error": str(refusal), "error_type": "DFAValidationError", "problems": refusal.problems}
        )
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
