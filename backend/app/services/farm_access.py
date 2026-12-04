"""Sample farms and farm-level access control shared by every router."""
from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.farm import Farm
from app.models.user import User

SAMPLE_FARMS: list[Dict[str, Any]] = [
    {
        "id": "farm_sample_bogura",
        "name": "Aman paddy — east plot",
        "name_bn": "আমন ধান — পূর্বের জমি",
        "crop": "rice",
        "district_id": "bogura",
        "lat": 24.86,
        "lng": 89.36,
        "area_acres": 1.6,
        "planting_date": "2026-07-28",
        "created_at": "2026-07-20T08:00:00.000Z",
        "sample": True,
    },
    {
        "id": "farm_sample_munshiganj",
        "name": "Potato — riverside field",
        "name_bn": "আলু — নদীর পাড়ের জমি",
        "crop": "potato",
        "district_id": "munshiganj",
        "lat": 23.53,
        "lng": 90.52,
        "area_acres": 0.9,
        "planting_date": "2026-11-05",
        "created_at": "2026-10-30T08:00:00.000Z",
        "sample": True,
    },
    {
        "id": "farm_sample_tangail",
        "name": "Mustard — north block",
        "name_bn": "সরিষা — উত্তরের খণ্ড",
        "crop": "mustard",
        "district_id": "tangail",
        "lat": 24.27,
        "lng": 89.93,
        "area_acres": 1.2,
        "planting_date": "2026-10-22",
        "created_at": "2026-10-18T08:00:00.000Z",
        "sample": True,
    },
]


def find_sample_farm(farm_id: str) -> Optional[Dict[str, Any]]:
    return next((sf for sf in SAMPLE_FARMS if sf["id"] == farm_id), None)


def _not_found() -> HTTPException:
    # 404 (not 403) so the response does not reveal that someone else's farm exists.
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Field not found")


def can_access_farm(farm: Farm, user: Optional[User]) -> bool:
    return user is not None and (farm.user_id == user.id or user.role == "admin")


def get_accessible_farm(farm_id: str, user: Optional[User], db: Session) -> Farm:
    """Return a persisted farm the user owns (or any farm for admins); otherwise 404."""
    farm = db.query(Farm).filter(Farm.id == farm_id).first()
    if farm is None or not can_access_farm(farm, user):
        raise _not_found()
    return farm


def resolve_farm_coords(
    farm_id: str,
    db: Session,
    user: Optional[User],
    lat: Optional[float] = None,
    lng: Optional[float] = None,
) -> Tuple[float, float]:
    """Coordinates for weather lookups.

    Sample farms are public. Persisted farms require ownership. Unknown ids (fields a guest
    created in their own browser) are accepted only when the client supplies lat/lng.
    """
    sample = find_sample_farm(farm_id)
    if sample:
        return sample["lat"], sample["lng"]
    farm = db.query(Farm).filter(Farm.id == farm_id).first()
    if farm is not None:
        if not can_access_farm(farm, user):
            raise _not_found()
        return farm.lat, farm.lng
    if lat is not None and lng is not None:
        return lat, lng
    raise _not_found()
