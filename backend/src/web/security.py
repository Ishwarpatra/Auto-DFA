"""Who is calling: the client address for rate limits, and the optional API key."""
import hmac
import ipaddress
import os
from typing import Optional

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader
from slowapi import Limiter
from slowapi.util import get_remote_address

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


async def verify_api_key(api_key: Optional[str] = Security(api_key_header)):
    """Validate API key if API_KEY env var is set. No-op when unset."""
    if API_KEY is None:
        return  # Auth disabled
    # Constant-time comparison of the two strings. surrogatepass: an environment
    # value that is not valid text must give a 401, not a crash.
    if api_key is None or not API_KEY.strip() or not hmac.compare_digest(
        api_key.encode("utf-8", "surrogatepass"), API_KEY.encode("utf-8", "surrogatepass")
    ):
        raise HTTPException(
            status_code=401,
            detail={
                "error": "Invalid or missing API key",
                "error_type": "AuthenticationError",
                "hint": "Provide a valid X-API-Key header."
            }
        )
