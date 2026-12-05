from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.config import settings
from app.services.demo_identity import is_demo_email
from app.services.geo import is_known_district, normalize_district

AreaUnit = Literal["acre", "bigha"]

# Tiny deny-list of the passwords people choose most. Not a substitute for a length rule.
_COMMON_PASSWORDS = {
    "12345678", "123456789", "1234567890", "11111111", "00000000", "87654321",
    "password", "password1", "password123", "qwertyui", "qwerty123", "iloveyou",
    "abc12345", "admin123", "admin1234", "welcome1", "letmein1", "bangladesh",
}


def validate_password_strength(password: str, email: Optional[str] = None) -> str:
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters long")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or len(set(lowered)) == 1:
        raise ValueError("This password is too common. Choose a less predictable one")
    if email and lowered == email.split("@")[0].lower():
        raise ValueError("Password must not be the same as your email name")
    return password


class UserRegister(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    email: EmailStr
    password: str = Field(..., max_length=128)
    name: str = Field(..., min_length=2, max_length=60)
    phone: Optional[str] = Field(None, max_length=32)
    district_id: str = Field("bogura", alias="districtId", max_length=64)
    area_unit: AreaUnit = Field("acre", alias="areaUnit")

    @field_validator("email")
    @classmethod
    def _not_a_demo_address(cls, value):
        # The demo address range is reserved for accounts made by the demo route (see demo_identity).
        if is_demo_email(str(value)):
            raise ValueError("This email address is reserved")
        return value

    @field_validator("district_id")
    @classmethod
    def _known_district(cls, value: str) -> str:
        if not is_known_district(value):
            raise ValueError("Unknown district")
        return normalize_district(value)

    @model_validator(mode="after")
    def _password_rules(self):
        validate_password_strength(self.password, str(self.email))
        return self


class UserLogin(BaseModel):
    email: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class ProfileUpdate(BaseModel):
    """Self-service profile fields. Role and other account properties are deliberately absent."""

    model_config = ConfigDict(populate_by_name=True)

    name: Optional[str] = Field(None, min_length=2, max_length=60)
    phone: Optional[str] = Field(None, max_length=32)
    district_id: Optional[str] = Field(None, alias="districtId", max_length=64)
    area_unit: Optional[AreaUnit] = Field(None, alias="areaUnit")
    weather_alerts: Optional[bool] = Field(None, alias="weatherAlerts")
    simulate_errors: Optional[bool] = Field(None, alias="simulateErrors")

    @field_validator("district_id")
    @classmethod
    def _known_district(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not is_known_district(value):
            raise ValueError("Unknown district")
        return normalize_district(value)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class ProfileOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    name: str
    phone: Optional[str] = None
    district_id: str = Field(..., alias="districtId")
    area_unit: str = Field(..., alias="areaUnit")
    weather_alerts: bool = Field(..., alias="weatherAlerts")
    simulate_errors: bool = Field(..., alias="simulateErrors")


class UserOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: str
    email: str
    role: str
    profile: ProfileOut
    created_at: str = Field(..., alias="createdAt")
    # True for the throwaway account made by "Try as demo farmer"; the UI says so on every screen.
    is_demo: bool = Field(False, alias="isDemo")


class Token(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    access_token: str = Field(..., alias="accessToken")
    token_type: str = Field("bearer", alias="tokenType")
    user: UserOut
