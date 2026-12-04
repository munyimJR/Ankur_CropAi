from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.farm import Farm
from app.models.user import User
from app.schemas.yield_schema import (
    ScenarioEstimateInput,
    ScenarioEstimateOut,
    YieldOverviewOut,
)
from app.security import get_optional_user
from app.services.farm_access import can_access_farm, find_sample_farm
from app.services.yield_service import yield_service

router = APIRouter(tags=["Yield Estimates (illustrative)"])


@router.get("/farms/{farm_id}/yield", response_model=YieldOverviewOut)
def get_farm_yield(
    farm_id: str,
    crop: Optional[str] = None,
    season: Optional[str] = None,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if not crop:
        sample = find_sample_farm(farm_id)
        farm = None if sample else db.query(Farm).filter(Farm.id == farm_id).first()
        if sample:
            crop = sample["crop"]
        elif farm is not None and can_access_farm(farm, current_user):
            crop = farm.crop
        else:
            crop = "rice"
    return yield_service.get_overview(crop=crop, season=season or "aman")


@router.post("/yield/estimate", response_model=ScenarioEstimateOut)
def estimate_yield_scenario(payload: ScenarioEstimateInput):
    return yield_service.estimate_scenario(payload)
