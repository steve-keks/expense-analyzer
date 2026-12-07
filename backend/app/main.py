"""FastAPI application. Serves the API and, after ``make build``, the React app."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config
from .api import catalog, imports, insights, transactions
from .db import init_db
from .security import LOCAL_HOSTS, SameOriginMiddleware


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


app = FastAPI(title="Cost Analyzer", version="1.0.0", lifespan=lifespan)
app.add_middleware(SameOriginMiddleware)
# Added last so it runs first: reject requests not addressed to this machine.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(LOCAL_HOSTS), www_redirect=False)


@app.get("/api/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok", "database": str(config.database_url()).split("///")[-1]}


app.include_router(imports.router)
app.include_router(transactions.router)
app.include_router(catalog.router)
app.include_router(insights.router)

if config.FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=config.FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        candidate = config.FRONTEND_DIST / path
        if path and candidate.is_file() and config.FRONTEND_DIST in candidate.resolve().parents:
            return FileResponse(candidate)
        return FileResponse(config.FRONTEND_DIST / "index.html")


def run() -> None:
    import uvicorn

    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT)


if __name__ == "__main__":
    run()
