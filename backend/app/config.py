import logging
import secrets
from pathlib import Path
from typing import List, Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
logger = logging.getLogger(__name__)

# Values that shipped in earlier versions of this repo (or are obvious placeholders).
# They are never accepted as a signing key, because anyone could read them on GitHub.
INSECURE_SECRET_KEYS = {
    "",
    "change-me",
    "changeme",
    "secret",
    "agripilot_bd_production_secure_secret_key_2026_bd",
}
DEV_SECRET_FILE = BASE_DIR / ".dev_secret_key"


class Settings(BaseSettings):
    BASE_DIR: Path = BASE_DIR
    PROJECT_NAME: str = "Ankur Backend API"
    PROJECT_TAGLINE: str = "Growing with you."
    VERSION: str = "1.1.0"
    API_V1_PREFIX: str = "/api/v1"

    # "development" generates a local signing key on first run; "production" refuses to
    # start without SECRET_KEY.
    ENVIRONMENT: str = "development"

    # Database
    DATABASE_URL: str = f"sqlite:///{BASE_DIR}/ankur.db"

    # Security & auth
    SECRET_KEY: str = ""
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    PASSWORD_HASH_ITERATIONS: int = 600_000  # OWASP guidance for PBKDF2-HMAC-SHA256
    PASSWORD_MIN_LENGTH: int = 8

    # Optional bootstrap administrator. Both must be set; the password is never logged
    # and never reset on restart once the account exists.
    ADMIN_EMAIL: Optional[str] = None
    ADMIN_PASSWORD: Optional[str] = None
    ADMIN_NAME: str = "Ankur Administrator"

    # One-click "demo farmer" (POST /auth/demo): a throwaway account with fictional fields and notes, for
    # judges and live demos. Unset means on in development and OFF in production, so a real deployment
    # never offers it by accident; set DEMO_LOGIN_ENABLED=true to offer it on a showcase deployment.
    DEMO_LOGIN_ENABLED: Optional[bool] = None
    DEMO_ACCOUNT_TTL_HOURS: int = Field(24, ge=1, le=168)  # demo accounts are deleted after this long
    DEMO_MAX_ACCOUNTS: int = Field(300, ge=1, le=5000)  # oldest are removed first once this many exist
    # Optional photos (with a manifest.json) that are really analysed by the model and added to a demo
    # account's scan history. Without them the demo account simply has no scans.
    DEMO_LEAVES_DIR: Path = BASE_DIR / "app" / "data" / "demo_leaves"

    # Abuse protection (in-memory, per process)
    RATE_LIMIT_ENABLED: bool = True
    TRUST_PROXY_HEADERS: bool = False  # honour X-Forwarded-For when behind a trusted proxy
    # How many trusted proxies sit in front of the app. The client address is the entry that many
    # places from the END of X-Forwarded-For: anything a client prepends is ignored. A wrong value is
    # safe but unhelpful (limits would then apply per proxy address instead of per client).
    TRUSTED_PROXY_HOPS: int = Field(1, ge=1, le=10)

    # CORS. Auth uses a Bearer header (no cookies), so credentials are not allowed.
    CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # When set to a built web app (the Vite `dist` folder), this process also serves it, so one
    # container is the whole product. Unset in development, where Vite serves the UI.
    FRONTEND_DIST: Optional[Path] = None

    # File storage
    UPLOAD_DIR: Path = BASE_DIR / "uploads"
    MAX_IMAGE_SIZE_BYTES: int = 8 * 1024 * 1024  # 8 MB
    MAX_IMAGE_PIXELS: int = 40_000_000
    ALLOWED_IMAGE_TYPES: List[str] = ["image/jpeg", "image/png", "image/webp"]
    MAX_MODEL_UPLOAD_BYTES: int = 300 * 1024 * 1024  # 300 MB

    # ML models
    MODELS_DIR: Path = BASE_DIR / "models_weights"
    # Below this top-class probability the result is "no confident match". Raised from 0.40 after
    # non-leaf photos (a harvest scene, a landscape) were labelled with diseases at 0.42-0.56.
    # PlantVillage-trained models have no "not a leaf" class, so this is a blunt, conservative guard.
    LOW_CONFIDENCE_THRESHOLD: float = 0.60
    # Occlusion explanations run 49 forward passes; the batch size sets peak memory, not speed.
    # Measured on EfficientNetV2-S: batch 16 peaks ~320 MB above idle, batch 4 ~110 MB, with the
    # same ~1.2 s latency. Raise it only on hosts with plenty of RAM.
    EXPLAIN_BATCH_SIZE: int = 4

    # Weather & external cache
    WEATHER_CACHE_TTL_SECONDS: int = 3600  # 1 hour
    WEATHER_CACHE_MAX_ENTRIES: int = 512
    OPEN_METEO_BASE_URL: str = "https://api.open-meteo.com/v1"

    # Optional AI advisor. Without LOVABLE_API_KEY the advisor stays rule-based (retrieval only).
    # With it, answers are written by a model reached through Lovable's AI gateway, but only from
    # retrieved knowledge-base passages. The key is server-side only and is never sent to browsers.
    LOVABLE_API_KEY: Optional[str] = None
    AI_GATEWAY_BASE_URL: str = "https://ai.gateway.lovable.dev/v1"
    ADVISOR_MODEL: str = "google/gemini-3.7-flash"
    ADVISOR_TIMEOUT_SECONDS: float = 20.0
    ADVISOR_MAX_AI_CALLS_PER_DAY: int = 300  # hard cap on gateway calls (credits)

    # Satellite vegetation: Sentinel-2 L2A through Microsoft Planetary Computer (anonymous).
    STAC_API_URL: str = "https://planetarycomputer.microsoft.com/api/stac/v1"
    PC_DATA_API_URL: str = "https://planetarycomputer.microsoft.com/api/data/v1"
    VEGETATION_CACHE_TTL_SECONDS: int = 6 * 3600
    VEGETATION_CACHE_MAX_ENTRIES: int = 256
    VEGETATION_LOOKBACK_DAYS: int = 75

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("DATABASE_URL")
    @classmethod
    def _use_the_installed_postgres_driver(cls, value: str) -> str:
        """Hosts (Render, Neon, Heroku...) hand out `postgres://` or `postgresql://` URLs, which
        SQLAlchemy would send to psycopg2. This project installs psycopg 3."""
        value = value.strip()
        for scheme in ("postgres://", "postgresql://"):
            if value.startswith(scheme):
                return "postgresql+psycopg://" + value[len(scheme):]
        return value

    @property
    def ai_enabled(self) -> bool:
        return bool((self.LOVABLE_API_KEY or "").strip())

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.strip().lower() == "production"

    @property
    def demo_login_enabled(self) -> bool:
        if self.DEMO_LOGIN_ENABLED is not None:
            return self.DEMO_LOGIN_ENABLED
        return not self.is_production


def _resolve_secret_key(current: Settings) -> str:
    key = (current.SECRET_KEY or "").strip()
    if key and key not in INSECURE_SECRET_KEYS:
        if len(key) < 32:
            logger.warning("SECRET_KEY is shorter than 32 characters; use a longer random value.")
        return key

    if key in INSECURE_SECRET_KEYS and key:
        logger.warning("SECRET_KEY is a known placeholder and is being ignored.")

    if current.is_production:
        raise RuntimeError(
            "SECRET_KEY is required when ENVIRONMENT=production. "
            "Generate one with: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
        )

    # Development: keep a stable per-machine key so local logins survive reloads.
    try:
        if DEV_SECRET_FILE.exists():
            stored = DEV_SECRET_FILE.read_text(encoding="utf-8").strip()
            if len(stored) >= 32:
                return stored
        generated = secrets.token_urlsafe(48)
        DEV_SECRET_FILE.write_text(generated, encoding="utf-8")
        logger.info("Generated a development signing key at %s (git-ignored).", DEV_SECRET_FILE.name)
        return generated
    except OSError:
        logger.warning("Could not persist a development signing key; using an ephemeral one.")
        return secrets.token_urlsafe(48)


settings = Settings()
settings.SECRET_KEY = _resolve_secret_key(settings)
settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
settings.MODELS_DIR.mkdir(parents=True, exist_ok=True)
