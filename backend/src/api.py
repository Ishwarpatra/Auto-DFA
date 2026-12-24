"""
Auto-DFA API

FastAPI-based REST API for the DFA Generator system.
Provides endpoints for DFA generation and health checks.

Security features:
  - Input sanitization (max length, whitespace stripping)
  - Rate limiting via slowapi (10 req/min on /generate), per client address;
    set TRUSTED_PROXY_IPS when behind a reverse proxy
  - Request body and field size limits
  - Slow work runs off the event loop with a time limit (see WorkPool)
  - Optional API key authentication (set API_KEY env var to enable)

This file assembles the application. The endpoints are in web/routers.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.responses import JSONResponse

# Configure logging before the imports below, some of which log or configure it too
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

from main import DFAGeneratorSystem
from web import security
from web.errors import is_development
from web.limits import BodySizeLimitMiddleware, MAX_REPORTED_ERRORS, MAX_REPORTED_TEXT
from web.routers import export, generate, health, machines, oracle, reverse, teaching
from web.security import limiter


# --- Lifespan Management (Replaces Global Variable) ---

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manage application lifecycle.
    Uses app.state for proper singleton management instead of global variables.
    """
    # Startup
    if security.API_KEY is None:
        logger.warning(
            "API_KEY is not set: authentication is OFF and anyone who can reach "
            "this port can use the API."
        )
    elif not security.API_KEY.strip():
        logger.warning(
            "API_KEY is set but blank: every request to a protected endpoint will be refused."
        )
    logger.info("Initializing DFA Generator System...")
    try:
        app.state.system = DFAGeneratorSystem()
        app.state.system_error = None
        logger.info("DFA Generator System initialized successfully!")
    except Exception as e:
        logger.error(f"Failed to initialize system: {e}")
        app.state.system = None
        app.state.system_error = str(e)
    
    yield
    
    logger.info("Shutting down DFA Generator System...")
    app.state.system = None


app = FastAPI(
    title="Auto-DFA API",
    version="1.0.0",
    description="AI-Powered DFA (Deterministic Finite Automaton) Generator",
    lifespan=lifespan
)

# Register rate limiter
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    """FastAPI's default 422 echoes the rejected input back; report only what was wrong."""
    errors = [
        {"type": e["type"],
         # a field name is the caller's own text and can be as long as the body
         "loc": [part[:MAX_REPORTED_TEXT] if isinstance(part, str) else part for part in e["loc"]],
         "msg": e["msg"][:MAX_REPORTED_TEXT]}
        for e in exc.errors()[:MAX_REPORTED_ERRORS]
    ]
    return JSONResponse({"detail": errors}, status_code=422)


# Added before CORS so that CORS wraps them and a browser can read a refusal.
# The last added runs first: a body declared too large is refused, then the caller
# is checked, and only after that is anything read.
app.add_middleware(security.EarlyRefusalMiddleware)
app.add_middleware(BodySizeLimitMiddleware)


# --- CORS Configuration ---
# Get allowed origins from environment variable or use defaults
ALLOWED_ORIGINS = os.environ.get(
    "CORS_ALLOWED_ORIGINS",
    "http://localhost:5173,http://localhost:3000"
).split(",")

# In development, allow all origins but WITHOUT credentials
# (CORS spec forbids allow_credentials=True with wildcard origin)
IS_DEV = is_development()
if IS_DEV:
    ALLOWED_ORIGINS = ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=not IS_DEV,  # Credentials incompatible with wildcard
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Endpoints, in the order the API documentation lists them ---
app.include_router(health.router)
app.include_router(generate.router)
app.include_router(export.router)
app.include_router(reverse.router)
app.include_router(teaching.router)


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "name": "Auto-DFA API",
        "version": "1.0.0",
        "description": "AI-Powered DFA Generator",
        "endpoints": {
            "/health": "Health check (GET)",
            "/generate": "Generate DFA from prompt (POST)",
            "/reverse-engineer": "Reverse engineer DFA from image diagram (POST)",
            "/reverse-engineer/confirm": "Confirm the arrows read from an image and get the DFA (POST)",
            "/export/json": "Export DFA as JSON file (POST)",
            "/export/dot": "Export DFA as Graphviz DOT file (POST)",
            "/oracle/verify": "Oracle truth verification (POST)",
            "/machines/nfa/run": "Run an NFA on a word (POST)",
            "/machines/nfa/to-dfa": "Subset construction, step by step (POST)",
            "/machines/nfa/minimise": "The smallest NFA for a small language (POST)",
            "/machines/regex/to-nfa": "Regular expression to NFA, step by step (POST)",
            "/machines/cfg/run": "Whether a grammar generates a word (POST)",
            "/machines/cfg/to-pda": "Grammar to pushdown automaton (POST)",
            "/machines/pda/run": "Run a pushdown automaton on a word (POST)",
            "/machines/tm/run": "Run a Turing machine on a word (POST)",
            "/teaching/syllabi": "Topics by university (GET)",
            "/teaching/lessons": "Lessons (GET)",
            "/teaching/exercises": "Exercises, without answers (GET)",
            "/teaching/mark": "Mark a submitted machine (POST)",
            "/teaching/explain": "A checked DFA with its explanation (POST)",
            "/teaching/minimise": "Minimisation steps (POST)"
        }
    }


app.include_router(oracle.router)
app.include_router(machines.router)


if __name__ == "__main__":
    import uvicorn
    
    host = os.environ.get("API_HOST", "0.0.0.0")
    port = int(os.environ.get("API_PORT", "8000"))
    
    uvicorn.run(app, host=host, port=port)
