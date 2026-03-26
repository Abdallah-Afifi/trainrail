from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from trainrail_api.db import init_db
from trainrail_api.routers import health, lineage, preflight, runs

@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
	init_db()
	yield


app = FastAPI(title="Trainrail API", version="0.1.0", lifespan=lifespan)


app.include_router(health.router)
app.include_router(preflight.router)
app.include_router(runs.router)
app.include_router(lineage.router)
