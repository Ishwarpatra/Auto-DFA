"""How errors are reported to the client."""
import logging
import os

from fastapi import HTTPException
from pydantic import ValidationError as PydanticValidationError

logger = logging.getLogger(__name__)


def is_development() -> bool:
    """In development, internal error messages are shown and any origin is allowed."""
    return os.environ.get("ENVIRONMENT") == "development"


IS_DEV = is_development()


def rejected_prompt(e: ValueError, hint: str) -> HTTPException:
    """core/ raises ValueError, with a message for the user, for a prompt it cannot take."""
    message = str(e)
    if isinstance(e, PydanticValidationError):  # also a ValueError, but internal detail
        logger.error(f"[API] Validation error: {message}")
        message = "This request could not be turned into a valid automaton."
    return HTTPException(
        status_code=400,
        detail={"error": message, "error_type": "ValidationError", "hint": hint}
    )
