import hashlib
import hmac
import os
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Dict, Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_PREFIX}/auth/login", auto_error=False)

_SCHEME = "pbkdf2_sha256"
_LEGACY_ITERATIONS = 100_000


def hash_password(password: str) -> str:
    """PBKDF2-HMAC-SHA256 with a random salt. Format: scheme$iterations$salt$hash."""
    iterations = settings.PASSWORD_HASH_ITERATIONS
    salt = os.urandom(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{_SCHEME}${iterations}${salt.hex()}${key.hex()}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Constant-time check. Also understands the legacy `salt$hash` format (100k rounds)."""
    try:
        if hashed_password.startswith(f"{_SCHEME}$"):
            _, iterations, salt_hex, key_hex = hashed_password.split("$")
            computed = hashlib.pbkdf2_hmac(
                "sha256", plain_password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
            ).hex()
            return hmac.compare_digest(key_hex, computed)
        salt, key = hashed_password.split("$")
        computed = hashlib.pbkdf2_hmac(
            "sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), _LEGACY_ITERATIONS
        ).hex()
        return hmac.compare_digest(key, computed)
    except Exception:
        return False


def needs_rehash(hashed_password: str) -> bool:
    """True for legacy hashes or hashes made with fewer rounds than the current setting."""
    if not hashed_password.startswith(f"{_SCHEME}$"):
        return True
    try:
        return int(hashed_password.split("$")[1]) < settings.PASSWORD_HASH_ITERATIONS
    except (IndexError, ValueError):
        return True


@lru_cache(maxsize=1)
def dummy_hash() -> str:
    """Hash verified against when a login id is unknown, so timing does not reveal accounts."""
    return hash_password("not-a-real-password")


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.PyJWTError:
        return None


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    if not token:
        raise _unauthorized("Authentication token required")
    payload = decode_access_token(token)
    if payload is None:
        raise _unauthorized("Invalid or expired authentication token")
    user_id = payload.get("sub")
    if not user_id:
        raise _unauthorized("Token missing subject")
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active:
        raise _unauthorized("User not found or inactive")
    return user


def get_optional_user(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> Optional[User]:
    """Guests are allowed: a missing, invalid or expired token simply means 'no user'."""
    if not token:
        return None
    payload = decode_access_token(token)
    if payload is None:
        return None
    user_id = payload.get("sub")
    if not user_id:
        return None
    return db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()


def get_current_admin(user: User = Depends(get_current_user)) -> User:
    # The role always comes from the database, never from a token claim.
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrative privileges required",
        )
    return user
