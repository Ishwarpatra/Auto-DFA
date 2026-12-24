"""Who is calling: the client address for rate limits, and the optional API key."""
import hmac
import ipaddress
import os
from typing import Optional

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from limits import parse
from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.responses import JSONResponse

# --- Rate Limiter ---
# Addresses or CIDR ranges of the reverse proxy, comma-separated. Only these may
# name the client, through X-Real-IP (which nginx overwrites on every request).
TRUSTED_PROXIES = [
    ipaddress.ip_network(part.strip())
    for part in os.environ.get("TRUSTED_PROXY_IPS", "").split(",")
    if part.strip()
]


def client_address(request: Request) -> str:
    """The address the rate limit is counted against."""
    peer = get_remote_address(request)
    try:
        if any(ipaddress.ip_address(peer) in network for network in TRUSTED_PROXIES):
            return str(ipaddress.ip_address(request.headers.get("x-real-ip", "")))
    except ValueError:
        pass  # not an IP address: count against the peer
    return peer


limiter = Limiter(key_func=client_address)

# --- API Key Auth (optional) ---
# Set API_KEY to enable auth; unset = disabled. A key that is set but blank is a
# configuration mistake, and every request to a protected endpoint is refused.
API_KEY = os.environ.get("API_KEY")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def _key_is_right(api_key: Optional[str]) -> bool:
    if API_KEY is None:
        return True  # Auth disabled
    # Constant-time comparison of the two strings. surrogatepass: an environment
    # value that is not valid text must give a 401, not a crash.
    return api_key is not None and bool(API_KEY.strip()) and hmac.compare_digest(
        api_key.encode("utf-8", "surrogatepass"), API_KEY.encode("utf-8", "surrogatepass")
    )


_BAD_KEY = {
    "error": "Invalid or missing API key",
    "error_type": "AuthenticationError",
    "hint": "Provide a valid X-API-Key header."
}


async def verify_api_key(api_key: Optional[str] = Security(api_key_header)):
    """Validate API key if API_KEY env var is set. No-op when unset."""
    if not _key_is_right(api_key):
        raise HTTPException(status_code=401, detail=_BAD_KEY)


# --- Checks made before the body is read ---
# More than all the per-address limits of the addresses that take a body, added up
# (about 1100 a minute), so a caller who keeps to those never meets it. It counts
# what they never see: requests refused before the address runs.
ALL_POSTS = parse("1800/minute")
# Wrong keys are counted apart, and the right key is still accepted: callers can
# share one network address, and one of them must not be able to lock out the rest.
# So this does not stop key guessing; a long random key does.
BAD_KEYS = parse("30/minute")


class EarlyRefusalMiddleware:
    """
    Refuse a caller before their request body is read.

    FastAPI reads and checks the body before it runs the key check or a rate
    limit. So every request that sends something is counted here, and a wrong key
    is turned away here. Every address that takes a body needs the key.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)

        request = Request(scope)  # the headers only
        address = client_address(request)
        if not _key_is_right(request.headers.get("x-api-key")):
            if limiter.enabled and not limiter.limiter.hit(BAD_KEYS, "bad-key", address):
                return await self._too_many()(scope, receive, send)
            return await JSONResponse({"detail": _BAD_KEY}, status_code=401)(scope, receive, send)
        if limiter.enabled and not limiter.limiter.hit(ALL_POSTS, "all-posts", address):
            return await self._too_many()(scope, receive, send)
        await self.app(scope, receive, send)

    @staticmethod
    def _too_many() -> JSONResponse:
        return JSONResponse({"error": "Rate limit exceeded"}, status_code=429, headers={"Retry-After": "60"})
