"""FastAPI application. Run: uvicorn mova_api.main:app"""

from typing import Annotated

from fastapi import Depends, FastAPI, Response, status

from .auth import router as auth_router
from .db import database_ok
from .internal import router as internal_router
from .monitor import router as monitor_router
from .public import router as public_router
from .public import shared_router

app = FastAPI(title="MOVA API", version="0.0.1")
app.include_router(auth_router)
app.include_router(public_router)
app.include_router(shared_router)
app.include_router(internal_router)
app.include_router(monitor_router)


@app.get("/api/health")
def health(response: Response, db_ok: Annotated[bool, Depends(database_ok)]) -> dict[str, str]:
    """Is the API up, and can it reach the database?"""
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "degraded", "database": "unavailable"}
    return {"status": "ok", "database": "ok"}
