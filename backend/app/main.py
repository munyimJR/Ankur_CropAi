import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal, init_db, seed_initial_data
from app.frontend import mount_frontend
from app.routers import (
    activity,
    advisory,
    auth,
    crop_scans,
    farms,
    market,
    models,
    overview,
    users,
    weather,
    yield_router,
)
from app.services.inference_service import inference_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing database schema...")
    init_db()
    seed_initial_data()
    logger.info(
        "Ankur Backend API v%s ready (%s, AI advisor %s).",
        settings.VERSION,
        settings.ENVIRONMENT,
        "on" if settings.ai_enabled else "off",
    )
    yield
    logger.info("Shutting down Ankur Backend API.")


def create_app(frontend_dist: Optional[Path] = None) -> FastAPI:
    """Build the application. With `frontend_dist` the API process also serves the built web app."""
    app = FastAPI(
        title=f"{settings.PROJECT_NAME} — {settings.PROJECT_TAGLINE}",
        version=settings.VERSION,
        description=(
            "Backend for the Ankur precision agriculture platform: authentication, farm management, "
            "Open-Meteo weather and climate-risk analysis, self-hosted ONNX crop-disease inference with "
            "occlusion explanations, Sentinel-2 vegetation maps, and a knowledge-base advisor with an "
            "optional AI wording step. Yield and market endpoints return clearly-labelled illustrative data."
        ),
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        lifespan=lifespan
    )

    # CORS: explicit origins only. The API authenticates with a Bearer header, never cookies.
    # (Irrelevant when the web app is served by this same process.)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    # JS/CSS are a few hundred KB uncompressed; compress anything compressible.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        # Voice questions need the microphone, for this site only. Nothing here uses the camera API,
        # location or payments, so those are switched off outright.
        response.headers.setdefault(
            "Permissions-Policy", "microphone=(self), camera=(), geolocation=(), payment=()"
        )
        return response

    # NOTE: uploaded photos are deliberately NOT served statically. They belong to farmers and are
    # only read by the inference code.

    @app.get("/health", tags=["Health"])
    @app.get(f"{settings.API_V1_PREFIX}/health", tags=["Health"])
    def health_check():
        """Real readiness checks: database round-trip and loaded ONNX models."""
        db_ok = True
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
        except Exception:
            logger.exception("Health check: database unreachable")
            db_ok = False

        loaded = sorted(mid for mid, sess in inference_engine.models.items() if sess.is_ready())
        healthy = db_ok and bool(loaded)
        body = {
            "status": "healthy" if healthy else "degraded",
            "service": "Ankur API",
            "version": settings.VERSION,
            "environment": settings.ENVIRONMENT,
            "database": "connected" if db_ok else "unreachable",
            "models": {"loaded": loaded, "count": len(loaded)},
            "advisor": "ai" if settings.ai_enabled else "knowledge-base",
        }
        return JSONResponse(body, status_code=200 if healthy else 503)

    # Register all API v1 routers
    prefix = settings.API_V1_PREFIX
    app.include_router(auth.router, prefix=prefix)
    app.include_router(activity.router, prefix=prefix)
    app.include_router(users.router, prefix=prefix)
    app.include_router(farms.router, prefix=prefix)
    app.include_router(crop_scans.router, prefix=prefix)
    app.include_router(weather.router, prefix=prefix)
    app.include_router(overview.router, prefix=prefix)
    app.include_router(advisory.router, prefix=prefix)
    app.include_router(yield_router.router, prefix=prefix)
    app.include_router(market.router, prefix=prefix)
    app.include_router(models.router, prefix=prefix)

    # Must come last: its catch-all route only sees paths nothing above claimed.
    if frontend_dist:
        mount_frontend(app, frontend_dist)
    return app


app = create_app(settings.FRONTEND_DIST)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
