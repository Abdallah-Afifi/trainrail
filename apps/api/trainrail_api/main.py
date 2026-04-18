from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging
import time
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from trainrail_api.db import init_db
from trainrail_api.limiter_setup import limiter
from trainrail_api.logging_utils import log_structured, setup_logging
from trainrail_api.security import initialize_security
from trainrail_api.routers import (
    datasets,
    environments,
    eval_jobs,
    health,
    lineage,
    metrics,
    preflight,
    runs,
    templates,
    uploads,
    workspaces,
)
from trainrail_api.schemas.errors import ErrorEnvelope

setup_logging()
logger = logging.getLogger("trainrail.api")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    initialize_security()
    yield


app = FastAPI(title="Trainrail API", version="0.1.0", lifespan=lifespan)
app.state.limiter = limiter


async def rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """
    Custom handler for rate limit exceeded errors.
    
    Returns ErrorEnvelope format (consistent with HTTPException handler) instead of
    default SlowAPI response. Includes request_id for better debugging/audit trail.
    
    This ensures clients expecting {error, message, details} structure receive
    consistent error responses across all error types (400, 429, etc).
    """
    request_id = getattr(request.state, "request_id", "unknown")
    
    # Extract limit info and convert to serializable format
    # exc.limit may be a Limit object, convert to string representation
    limit_str = str(getattr(exc, "limit", "unknown"))
    
    payload = ErrorEnvelope(
        error="rate_limit_exceeded",
        message=f"Rate limit exceeded: {exc.detail}",
        details=[
            {
                "limit": limit_str,
                "request_id": request_id,
            }
        ]
    )
    return JSONResponse(
        status_code=429,
        content=payload.model_dump(),
        headers={"X-Request-ID": request_id}
    )


app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", f"req_{uuid.uuid4().hex[:12]}")
    request.state.request_id = request_id
    
    # Generate upload_id for correlation in logs (even before save_upload)
    # This allows sandbox/validation logs to reference upload_id, improving audit trail
    upload_id = f"upl_{uuid.uuid4().hex[:16]}"
    request.state.upload_id = upload_id
    
    start = time.perf_counter()

    response = await call_next(request)
    duration_ms = int((time.perf_counter() - start) * 1000)

    response.headers["X-Request-ID"] = request_id
    log_structured(
        logger,
        "info",
        "http_request",
        request_id=request_id,
        method=request.method,
        path=request.url.path,
        status_code=response.status_code,
        duration_ms=duration_ms,
    )
    return response


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    payload = ErrorEnvelope(
        error="http_error",
        message=str(exc.detail),
        details=[{"status_code": exc.status_code}, {"request_id": request_id}],
    )
    return JSONResponse(status_code=exc.status_code, content=payload.model_dump())


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    payload = ErrorEnvelope(
        error="validation_error",
        message="Invalid request payload",
        details=[*exc.errors(), {"request_id": request_id}],
    )
    return JSONResponse(status_code=422, content=payload.model_dump())


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception("Unhandled exception request_id=%s", request_id, exc_info=exc)
    payload = ErrorEnvelope(
        error="internal_error",
        message="Unexpected server error",
        details=[{"request_id": request_id}],
    )
    return JSONResponse(status_code=500, content=payload.model_dump())


app.include_router(health.router)
app.include_router(preflight.router)
app.include_router(datasets.router)
app.include_router(environments.router)
app.include_router(templates.router)
app.include_router(runs.router)
app.include_router(eval_jobs.router)
app.include_router(lineage.router)
app.include_router(metrics.router)
app.include_router(uploads.router)
app.include_router(workspaces.router)
