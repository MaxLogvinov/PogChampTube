"""FastAPI application factory."""

from fastapi import FastAPI

from app.modules.health.router import router as health_router
from app.modules.media_auth.router import router as media_auth_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="PogChampTube API",
        version="0.1.0",
        description="YouTube-like video hosting. Interactive docs are served by nginx at /docs.",
        # Swagger UI is served as static files by nginx (strict CSP, no CDN, no inline scripts).
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    app.include_router(health_router)
    app.include_router(media_auth_router)
    return app


app = create_app()
