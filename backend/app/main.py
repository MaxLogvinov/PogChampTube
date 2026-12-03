"""FastAPI application factory."""

from fastapi import FastAPI

from app.core.config import get_settings
from app.core.csrf import CSRFMiddleware
from app.core.errors import install_error_handlers
from app.core.nul_guard import NulGuardMiddleware
from app.modules.auth.router import router as auth_router
from app.modules.channels.router import router as channels_router
from app.modules.comments.router import router as comments_router
from app.modules.feed.router import router as feed_router
from app.modules.health.router import router as health_router
from app.modules.history.router import router as history_router
from app.modules.images.router import router as images_router
from app.modules.media_auth.router import router as media_auth_router
from app.modules.moderation.router import router as moderation_router
from app.modules.playlists.router import router as playlists_router
from app.modules.reactions.router import router as reactions_router
from app.modules.videos.router import router as videos_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="PogChampTube API",
        version="0.1.0",
        description=(
            "YouTube-like video hosting.\n\n"
            "Authentication: `pct_session` cookie. Every state-changing request must send "
            "`X-Requested-With: XMLHttpRequest` and come from the site's origin (CSRF).\n\n"
            'Errors: `{"error": {"code": "...", "message": "..."}}`.'
        ),
        # Swagger UI is served as static files by nginx (strict CSP, no CDN, no inline scripts).
        docs_url=None,
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    install_error_handlers(app)
    app.add_middleware(NulGuardMiddleware)
    app.add_middleware(CSRFMiddleware, allowed_origin=get_settings().public_origin)
    app.include_router(health_router)
    app.include_router(media_auth_router)
    app.include_router(auth_router)
    app.include_router(videos_router)
    app.include_router(reactions_router)
    app.include_router(comments_router)
    app.include_router(channels_router)
    app.include_router(playlists_router)
    app.include_router(feed_router)
    app.include_router(history_router)
    app.include_router(images_router)
    app.include_router(moderation_router)
    return app


app = create_app()
