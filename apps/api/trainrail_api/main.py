from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from trainrail_api.db import init_db
from trainrail_api.routers import health, lineage, metrics, preflight, runs
from trainrail_api.schemas.errors import ErrorEnvelope

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
	init_db()
	yield


app = FastAPI(title="Trainrail API", version="0.1.0", lifespan=lifespan)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
	payload = ErrorEnvelope(
		error="http_error",
		message=str(exc.detail),
		details=[{"status_code": exc.status_code}],
	)
	return JSONResponse(status_code=exc.status_code, content=payload.model_dump())


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
	payload = ErrorEnvelope(
		error="validation_error",
		message="Invalid request payload",
		details=exc.errors(),
	)
	return JSONResponse(status_code=422, content=payload.model_dump())


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
	payload = ErrorEnvelope(
		error="internal_error",
		message="Unexpected server error",
		details=[],
	)
	return JSONResponse(status_code=500, content=payload.model_dump())


app.include_router(health.router)
app.include_router(preflight.router)
app.include_router(runs.router)
app.include_router(lineage.router)
app.include_router(metrics.router)
