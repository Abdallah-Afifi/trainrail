from fastapi import FastAPI

from trainrail_api.routers import health, lineage, preflight, runs

app = FastAPI(title="Trainrail API", version="0.1.0")

app.include_router(health.router)
app.include_router(preflight.router)
app.include_router(runs.router)
app.include_router(lineage.router)
