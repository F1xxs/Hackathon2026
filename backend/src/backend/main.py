from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from backend.api.accounts import router as accounts_router
from backend.api.analytics import router as analytics_router
from backend.api.conversations import router as conversations_router
from backend.api.knowledge import router
from backend.api.materials import router as materials_router
from backend.api.organization import router as organization_router
from backend.core.config import Settings
from backend.core.helpers import ApiError
from backend.core.security import authorize
from backend.db.database import Database
from backend.services.embeddings import EmbeddingError, Embeddings
from backend.services.knowledge import KnowledgeService
from backend.services.llm import LLM
from backend.workers.indexer import IndexWorker
from backend.workers.tutor import TutorWorker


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
        app.state.llm = LLM(settings)
        app.state.llm.database = database
        app.state.tutor_worker = TutorWorker(database, app.state.llm)
        if settings.worker_enabled:
            worker.start()
            app.state.tutor_worker.start()
        try:
            yield
        finally:
            if settings.worker_enabled:
                await run_in_threadpool(app.state.tutor_worker.close)
            await run_in_threadpool(worker.close)
            embeddings.close()
            app.state.llm.close()
            database.pool.close()

    app = FastAPI(
        title="University Tutor API",
        lifespan=lifespan,
        max_body_size=settings.max_request_bytes,
        form_limits={"max_files": settings.max_files_per_request, "max_fields": 10},
    )
    app.state.settings = settings

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            {
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
            status_code=exc.status,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Do not echo input values (passwords and submitted answers may be sensitive).
        return JSONResponse(
            {
                "error": {
                    "code": "invalid_input",
                    "message": "Invalid request input.",
                    "details": {
                        "fields": [
                            ".".join(str(p) for p in e["loc"]) for e in exc.errors()
                        ]
                    },
                }
            },
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if request.url.path.startswith(("/api/auth", "/api/subjects", "/api/chats")):
            codes = {
                404: "not_found",
                405: "method_not_allowed",
                413: "payload_too_large",
            }
            return JSONResponse(
                {
                    "error": {
                        "code": codes.get(exc.status_code, "http_error"),
                        "message": str(exc.detail),
                        "details": {},
                    }
                },
                status_code=exc.status_code,
                headers=exc.headers,
            )
        return JSONResponse(
            {"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers
        )

    @app.middleware("http")
    async def private_responses(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith(("/api/auth", "/api/subjects", "/api/chats")):
            response.headers["Cache-Control"] = "no-store"
        return response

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
    app.include_router(accounts_router)
    app.include_router(conversations_router)
    app.include_router(analytics_router)
    app.include_router(materials_router)
    app.include_router(organization_router)
    return app


app = create_app()
