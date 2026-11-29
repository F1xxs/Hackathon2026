from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from backend.api.accounts import password_hash, router as accounts_router
from backend.api.analytics import router as analytics_router
from backend.api.conversations import router as conversations_router
from backend.api.knowledge import router
from backend.api.materials import router as materials_router
from backend.api.materials import preview_router as material_preview_router
from backend.api.subjects import router as subjects_router
from backend.core.config import Settings
from backend.core.helpers import ApiError, uid
from backend.core.request_logging import (
    configure_request_logging,
    middleware_note,
    pretty_logging_middleware,
)
from backend.core.security import authorize
from backend.db.database import Database
from backend.remote_connect.gateway import MCPGateway
from backend.remote_connect.device_router import router as device_router
from backend.remote_connect.registry import ConnectionRegistry
from backend.remote_connect.router import create_router
from backend.schemas.watchdog import WatchdogProjectSettings
from backend.services.embeddings import EmbeddingError, Embeddings
from backend.services.knowledge import KnowledgeService
from backend.services.llm import LLM
from backend.services.chat_completion import ChatCompletion
from backend.services.project_tutor import ProjectTutor
from backend.services.project_context import ProjectContext
from backend.services.vision import Vision
from backend.watchdog.coordinator import WatchdogCoordinator
from backend.watchdog.hub import HintEventHub
from backend.watchdog.pipeline import ReviewPipeline
from backend.watchdog.publisher import HintPublisher
from backend.watchdog.reviewer import WatchdogReviewer
from backend.watchdog.router import create_watchdog_router
from backend.watchdog.scheduler import ReviewScheduler
from backend.watchdog.settings_store import WatchdogSettingsStore
from backend.watchdog.store import WatchdogStore
from backend.workers.indexer import IndexWorker
from backend.workers.tutor import TutorWorker


def ensure_test_teacher(database: Database, settings: Settings) -> None:
    """Dev/test convenience: guarantee one teacher account exists on startup.
    Idempotent — reruns update the password rather than creating duplicates."""
    with database.connection() as conn:
        conn.execute(
            """INSERT INTO app_users VALUES (%s,%s,%s,%s,'teacher')
            ON CONFLICT(email) DO UPDATE SET password_hash=EXCLUDED.password_hash""",
            (
                uid("user"),
                settings.test_teacher_email,
                password_hash(settings.test_teacher_password),
                "Test Teacher",
            ),
        )


def ensure_test_student(database: Database, settings: Settings) -> None:
    """Dev/test convenience: guarantee one student account exists on startup.
    Idempotent — reruns update the password rather than creating duplicates."""
    with database.connection() as conn:
        conn.execute(
            """INSERT INTO app_users VALUES (%s,%s,%s,%s,'student')
            ON CONFLICT(email) DO UPDATE SET password_hash=EXCLUDED.password_hash""",
            (
                uid("user"),
                settings.test_student_email,
                password_hash(settings.test_student_password),
                "Test Student",
            ),
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_request_logging()
    registry = ConnectionRegistry()
    gateway = MCPGateway(registry)
    database = Database(settings)
    hint_hub = HintEventHub()
    hint_publisher = HintPublisher(hint_hub, registry)
    watchdog_store = WatchdogStore(database)
    watchdog_project_settings = WatchdogSettingsStore(
        database,
        WatchdogProjectSettings(
            enabled=settings.watchdog_enabled,
            triage_model=settings.watchdog_triage_model,
            cooldown_seconds=settings.watchdog_cooldown_seconds,
        ),
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        async with AsyncExitStack() as resources:
            settings.storage_dir.mkdir(parents=True, exist_ok=True)
            resources.callback(database.pool.close)
            await run_in_threadpool(database.open)
            if settings.create_test_teacher:
                await run_in_threadpool(ensure_test_teacher, database, settings)
            if settings.create_test_student:
                await run_in_threadpool(ensure_test_student, database, settings)
            embeddings = Embeddings(settings)
            resources.callback(embeddings.close)
            vision = Vision(settings)
            resources.callback(vision.close)
            app.state.knowledge = KnowledgeService(database, embeddings, settings)
            app.state.llm = LLM(settings)
            resources.callback(app.state.llm.close)
            completion = ChatCompletion(settings)
            resources.push_async_callback(completion.close)
            app.state.project_tutor = ProjectTutor(registry, completion, persona=settings.tutor_persona)
            scheduler = ReviewScheduler(settings)
            watchdog = WatchdogCoordinator(watchdog_store, scheduler, settings)
            review_pipeline = ReviewPipeline(
                watchdog_store,
                watchdog_project_settings,
                WatchdogReviewer(registry, completion, settings),
                hint_publisher,
                scheduler,
                settings,
                watchdog.is_current,
            )
            app.state.watchdog = watchdog
            await scheduler.start(review_pipeline.run)
            resources.push_async_callback(scheduler.stop)
            worker = IndexWorker(database, embeddings, settings, vision)
            app.state.tutor_worker = TutorWorker(database, app.state.llm)
            if settings.worker_enabled:
                worker.start()
                resources.push_async_callback(run_in_threadpool, worker.close)
                app.state.tutor_worker.start()
                resources.push_async_callback(run_in_threadpool, app.state.tutor_worker.close)
            await resources.enter_async_context(gateway.manager.run())
            yield

    app = FastAPI(
        title="University Tutor API",
        lifespan=lifespan,
        max_body_size=settings.max_request_bytes,
        form_limits={"max_files": settings.max_files_per_request, "max_fields": 10},
    )
    app.state.settings = settings
    app.state.connections = registry
    app.state.project_context = ProjectContext(registry)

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
        if request.url.path.startswith(("/api/auth", "/api/subjects", "/api/chats", "/api/remote-connect")):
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
        if request.url.path.startswith(("/api/auth", "/api/subjects", "/api/chats", "/api/remote-connect")):
            response.headers["Cache-Control"] = "no-store"
            middleware_note(request, "private_responses", "set Cache-Control: no-store")
        else:
            middleware_note(request, "private_responses", "pass-through (path not private)")
        return response

    @app.middleware("http")
    async def authenticate_before_upload_parsing(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if request.url.path.startswith("/api/knowledge"):
            is_admin_route = request.url.path.rstrip("/") == "/api/knowledge/files"
            try:
                authorize(
                    request.headers.get("authorization"),
                    settings,
                    admin=is_admin_route,
                )
                middleware_note(
                    request,
                    "authenticate_before_upload_parsing",
                    f"authorized (admin_required={is_admin_route})",
                )
            except HTTPException as exc:
                middleware_note(
                    request,
                    "authenticate_before_upload_parsing",
                    f"rejected: {exc.status_code} {exc.detail}",
                )
                return JSONResponse(
                    {"detail": exc.detail},
                    status_code=exc.status_code,
                    headers=exc.headers,
                )
        else:
            middleware_note(
                request,
                "authenticate_before_upload_parsing",
                "pass-through (not /api/knowledge)",
            )
        return await call_next(request)

    @app.middleware("http")
    async def request_logging(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        return await pretty_logging_middleware(request, call_next)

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
    app.include_router(subjects_router)
    app.include_router(conversations_router)
    app.include_router(analytics_router)
    app.include_router(materials_router)
    app.include_router(material_preview_router)
    app.include_router(device_router)
    app.include_router(create_router(registry))
    app.include_router(create_watchdog_router(
        watchdog_store, hint_hub, settings, watchdog_project_settings, hint_publisher,
    ))
    app.mount("/api/remote-connect/mcp", gateway)
    return app


app = create_app()
