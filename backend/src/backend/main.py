from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from backend.auth import authorize
from backend.config import Settings
from backend.database import Database
from backend.embeddings import EmbeddingError, Embeddings
from backend.knowledge import KnowledgeService
from backend.routes import router
from backend.worker import IndexWorker


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.storage_dir.mkdir(parents=True, exist_ok=True)
        database = Database(settings)
        await run_in_threadpool(database.open)
        embeddings = Embeddings(settings)
        worker = IndexWorker(database, embeddings, settings)
        app.state.knowledge = KnowledgeService(database, embeddings, settings)
        if settings.worker_enabled:
            worker.start()
        try:
            yield
        finally:
            if settings.worker_enabled:
                await run_in_threadpool(worker.close)
            embeddings.close()
            database.pool.close()

    app = FastAPI(
        title="Knowledge API",
        lifespan=lifespan,
        max_body_size=settings.max_request_bytes,
        form_limits={"max_files": settings.max_files_per_request, "max_fields": 10},
    )
    app.state.settings = settings

    @app.middleware("http")
    async def authenticate_before_upload_parsing(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.url.path.startswith("/api/knowledge"):
            try:
                authorize(
                    request.headers.get("authorization"),
                    settings,
                    admin=request.url.path.rstrip("/") == "/api/knowledge/files",
                )
            except HTTPException as exc:
                return JSONResponse(
                    {"detail": exc.detail},
                    status_code=exc.status_code,
                    headers=exc.headers,
                )
        return await call_next(request)

    @app.exception_handler(EmbeddingError)
    async def embedding_error(request: Request, exc: EmbeddingError) -> JSONResponse:
        return JSONResponse(
            {
                "detail": "Embedding provider unavailable. Check configuration and retry."
            },
            status_code=503,
        )

    @app.get("/api/health")
    def health() -> dict[str, str]:
        with app.state.knowledge.database.connection() as conn:
            conn.execute("SELECT 1")
        return {"status": "ok"}

    app.include_router(router)
    return app


app = create_app()
