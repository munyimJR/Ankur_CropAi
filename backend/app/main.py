import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import settings
from app.database import SessionLocal, init_db, seed_initial_data
from app.routers import (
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
    logger.info("Ankur Backend API v%s ready (%s).", settings.VERSION, settings.ENVIRONMENT)
    yield
    logger.info("Shutting down Ankur Backend API.")


app = FastAPI(
    title=f"{settings.PROJECT_NAME} — {settings.PROJECT_TAGLINE}",
    version=settings.VERSION,
    description=(
        "Backend for the Ankur precision agriculture platform: authentication, farm management, "
        "Open-Meteo weather and climate-risk analysis, and self-hosted ONNX crop-disease inference. "
        "Yield and market endpoints return clearly-labelled illustrative data."
    ),
    openapi_url="/api/v1/openapi.json",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    lifespan=lifespan
)

# CORS: explicit origins only. The API authenticates with a Bearer header, never cookies.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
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
    }
    return JSONResponse(body, status_code=200 if healthy else 503)


# Register all API v1 routers
prefix = settings.API_V1_PREFIX
app.include_router(auth.router, prefix=prefix)
app.include_router(users.router, prefix=prefix)
app.include_router(farms.router, prefix=prefix)
app.include_router(crop_scans.router, prefix=prefix)
app.include_router(weather.router, prefix=prefix)
app.include_router(overview.router, prefix=prefix)
app.include_router(advisory.router, prefix=prefix)
app.include_router(yield_router.router, prefix=prefix)
app.include_router(market.router, prefix=prefix)
app.include_router(models.router, prefix=prefix)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
