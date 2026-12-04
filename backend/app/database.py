import logging
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.pool import StaticPool

from app.config import settings

logger = logging.getLogger(__name__)

_IN_MEMORY_SQLITE = ("sqlite://", "sqlite:///:memory:")


def _engine_options(url: str) -> dict:
    options: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
        if url in _IN_MEMORY_SQLITE:
            # One shared connection so every session sees the same in-memory database.
            options["poolclass"] = StaticPool
    return options


engine = create_engine(settings.DATABASE_URL, **_engine_options(settings.DATABASE_URL))

if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _enable_sqlite_foreign_keys(dbapi_connection, _record):
        # SQLite ignores foreign keys unless asked; Postgres always enforces them.
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    Base.metadata.create_all(bind=engine)


# Accounts that earlier versions of this project created with passwords published in the
# repository. They are retired on startup if they still use those passwords.
_LEGACY_DEFAULT_ADMINS = {
    "polash@ankur.ag": "2002",
    "admin@ankur.ag": "admin123456",
}


def _retire_legacy_default_admins(db: Session) -> None:
    from app.models.user import User
    from app.security import hash_password, verify_password

    configured = (settings.ADMIN_EMAIL or "").strip().lower()
    for email, known_password in _LEGACY_DEFAULT_ADMINS.items():
        user = db.query(User).filter(User.email == email).first()
        if user is None or not verify_password(known_password, user.hashed_password):
            continue
        if email == configured and settings.ADMIN_PASSWORD:
            user.hashed_password = hash_password(settings.ADMIN_PASSWORD)
            logger.warning("Rotated the legacy default password for %s using ADMIN_PASSWORD.", email)
        else:
            user.is_active = False
            logger.warning(
                "Disabled %s: it still used a password that was published in the repository.", email
            )
    db.commit()


def _ensure_configured_admin(db: Session) -> None:
    from app.models.user import User, Profile
    from app.security import hash_password

    email = (settings.ADMIN_EMAIL or "").strip().lower()
    password = settings.ADMIN_PASSWORD
    if not email and not password:
        logger.info("No ADMIN_EMAIL/ADMIN_PASSWORD configured; no administrator account is seeded.")
        return
    if not email or not password:
        logger.warning("Both ADMIN_EMAIL and ADMIN_PASSWORD must be set to seed an administrator; skipping.")
        return
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        logger.warning("ADMIN_PASSWORD is shorter than %d characters; skipping admin seed.", settings.PASSWORD_MIN_LENGTH)
        return

    user = db.query(User).filter(User.email == email).first()
    if user is None:
        user = User(email=email, hashed_password=hash_password(password), role="admin", is_active=True)
        db.add(user)
        db.flush()
        db.add(Profile(
            user_id=user.id,
            name=settings.ADMIN_NAME,
            district_id="dhaka",
            area_unit="acre",
            weather_alerts=True,
            simulate_errors=False,
        ))
        logger.info("Created administrator %s.", email)
    elif user.role != "admin" or not user.is_active:
        # The password of an existing account is never overwritten from the environment.
        user.role = "admin"
        user.is_active = True
        logger.info("Promoted existing account %s to administrator.", email)
    db.commit()


def seed_initial_data():
    from app.services.registry_seed import seed_default_models

    db = SessionLocal()
    try:
        _retire_legacy_default_admins(db)
        _ensure_configured_admin(db)
        seed_default_models(db)
    except Exception:
        db.rollback()
        logger.exception("Error seeding initial data")
    finally:
        db.close()
