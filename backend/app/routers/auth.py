import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.user import User, Profile
from app.ratelimit import demo_limiter, login_failures, login_limiter, register_limiter
from app.schemas.auth import (
    PasswordResetRequest,
    ProfileOut,
    ProfileUpdate,
    Token,
    UserLogin,
    UserOut,
    UserRegister,
)
from app.services.accounts import delete_user_and_files
from app.services.demo_account import create_demo_account, purge_demo_accounts
from app.services.demo_identity import is_demo_email
from app.security import (
    create_access_token,
    dummy_hash,
    get_current_user,
    hash_password,
    needs_rehash,
    verify_password,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _ensure_profile(user: User, db: Session) -> Profile:
    if user.profile is None:
        profile = Profile(user_id=user.id, name=user.email.split("@")[0][:60] or "Farmer", district_id="bogura")
        db.add(profile)
        db.commit()
        db.refresh(user)
    return user.profile


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        role=user.role,
        profile=ProfileOut.model_validate(user.profile),
        createdAt=user.created_at.isoformat(),
        isDemo=is_demo_email(user.email),
    )


def _token_response(user: User) -> Token:
    # Only the subject goes into the token; role and status are always read from the database.
    token = create_access_token({"sub": user.id})
    return Token(accessToken=token, tokenType="bearer", user=_user_out(user))


@router.post(
    "/register",
    response_model=Token,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(register_limiter)],
)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    email = payload.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists")

    user = User(email=email, hashed_password=hash_password(payload.password), role="farmer", is_active=True)
    db.add(user)
    try:
        db.flush()
        db.add(Profile(
            user_id=user.id,
            name=payload.name,
            phone=payload.phone,
            district_id=payload.district_id,
            area_unit=payload.area_unit,
            weather_alerts=True,
            simulate_errors=False,
        ))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A user with this email already exists")
    db.refresh(user)
    return _token_response(user)


@router.post("/login", response_model=Token, dependencies=[Depends(login_limiter)])
def login(payload: UserLogin, db: Session = Depends(get_db)):
    login_id = payload.email.strip().lower()
    login_failures.check(login_id)

    user = db.query(User).filter(User.email == login_id).first()
    # Always run one password verification so response time does not reveal whether the
    # account exists.
    password_ok = verify_password(payload.password, user.hashed_password if user else dummy_hash())
    if user is None or not password_ok:
        login_failures.hit(login_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is deactivated")

    login_failures.clear(login_id)
    if needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(payload.password)
        db.commit()
    _ensure_profile(user, db)
    return _token_response(user)


@router.get("/options")
def auth_options():
    """What this server offers at sign-in, so the UI only shows buttons that will work."""
    return {"demoLogin": settings.demo_login_enabled}


@router.post(
    "/demo",
    response_model=Token,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(demo_limiter)],
)
def demo_login(db: Session = Depends(get_db)):
    """A fresh throwaway "demo farmer" with fictional fields and notes, so no one has to sign up to
    look around. Off unless the deployment turns it on (see DEMO_LOGIN_ENABLED)."""
    if not settings.demo_login_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Demo sign-in is not available here")
    purge_demo_accounts(db)
    return _token_response(create_demo_account(db))


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _ensure_profile(current_user, db)
    return _user_out(current_user)


@router.patch("/me", response_model=UserOut)
def update_me(payload: ProfileUpdate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    profile = _ensure_profile(current_user, db)
    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    for field, value in changes.items():
        setattr(profile, field, value)
    profile.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(current_user)
    return _user_out(current_user)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Permanently removes the account, its farms, scans and the uploaded photos."""
    delete_user_and_files(db, current_user)
    return None


@router.post("/password-reset", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def request_password_reset(_payload: PasswordResetRequest):
    """Email delivery is not configured in this deployment, so no reset link can be sent."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Password reset by email is not configured. Ask an administrator to reset your password.",
    )
