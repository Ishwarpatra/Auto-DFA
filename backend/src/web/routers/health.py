"""GET /health."""
from fastapi import APIRouter, Request
from pydantic import BaseModel

from web.security import limiter

router = APIRouter()


class HealthResponse(BaseModel):
    status: str
    system_initialized: bool
    message: str
    version: str = "1.0.0"


@router.get("/health", response_model=HealthResponse)
@limiter.limit("60/minute")
async def health_check(request: Request):
    """Health check endpoint to verify API is running."""
    system_initialized = (
        hasattr(request.app.state, 'system') and 
        request.app.state.system is not None
    )
    
    return HealthResponse(
        status="healthy" if system_initialized else "degraded",
        system_initialized=system_initialized,
        message="Auto-DFA API is running" if system_initialized else "System not fully initialized"
    )
