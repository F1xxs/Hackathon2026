from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.remote_connect.gateway import MCPGateway
from backend.remote_connect.registry import ConnectionRegistry
from backend.remote_connect.router import create_router


def create_app() -> FastAPI:
    registry = ConnectionRegistry()
    gateway = MCPGateway(registry)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        async with gateway.manager.run():
            yield

    app = FastAPI(title="Hackathon API", lifespan=lifespan)
    app.include_router(create_router(registry))
    app.mount("/api/remote-connect/mcp", gateway)

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
