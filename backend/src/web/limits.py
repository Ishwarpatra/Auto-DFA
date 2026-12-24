"""Size limits, and the middleware that refuses an oversized request body."""
from typing import Dict

from fastapi import HTTPException
from starlette.responses import JSONResponse

# --- Request Size Limits ---
MAX_IMAGE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_JSON_BODY_BYTES = 64 * 1024
# The multipart envelope around the image needs some room of its own.
MAX_UPLOAD_BODY_BYTES = MAX_IMAGE_SIZE_BYTES + 64 * 1024
MAX_REPORTED_ERRORS = 5
# a field name or message in an error reply is cut to this many characters
MAX_REPORTED_TEXT = 200

MAX_ORACLE_PATTERN_LENGTH = 50
MAX_ORACLE_SYMBOLS = 36
MAX_ORACLE_TEST_STRINGS = 500
MAX_ORACLE_STRING_LENGTH = 100
MAX_ORACLE_EXACT_LENGTH = 1000
# JSON can spell one character in 12 bytes (a surrogate pair of \uXXXX escapes),
# so the largest legal oracle request is well over the general limit.
MAX_ORACLE_BODY_BYTES = (
    MAX_JSON_BODY_BYTES + 12 * MAX_ORACLE_STRING_LENGTH * MAX_ORACLE_TEST_STRINGS
)


def _too_large_detail(limit: int) -> Dict[str, str]:
    return {
        "error": "Request is too large.",
        "error_type": "PayloadTooLarge",
        "hint": f"The request body may be at most {limit} bytes."
    }


class BodySizeLimitMiddleware:
    """
    Refuse oversized request bodies before they are parsed.

    FastAPI reads the whole body before it runs the API key check, so the
    limit has to be enforced here. The declared Content-Length is checked
    first, then the bytes actually received (chunked requests declare none).
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        limit = {
            "/reverse-engineer": MAX_UPLOAD_BODY_BYTES,
            "/oracle/verify": MAX_ORACLE_BODY_BYTES,
        }.get(scope["path"].rstrip("/"), MAX_JSON_BODY_BYTES)

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            response = JSONResponse({"detail": _too_large_detail(limit)}, status_code=413)
            return await response(scope, receive, send)

        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(status_code=413, detail=_too_large_detail(limit))
            return message

        await self.app(scope, limited_receive, send)
