from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.weather import ClimateOverviewOut, ClimateRiskOut
from app.security import get_optional_user
from app.services.farm_access import resolve_farm_coords
from app.services.geo import BD_LAT_RANGE, BD_LNG_RANGE
from app.services.weather_service import weather_service

router = APIRouter(tags=["Weather & Climate Intelligence"])

# Fields a guest created in their own browser are unknown to the server, so the client
# passes their coordinates (restricted to Bangladesh).
LatQuery = Query(None, ge=BD_LAT_RANGE[0], le=BD_LAT_RANGE[1], description="Latitude for fields unknown to the server")
LngQuery = Query(None, ge=BD_LNG_RANGE[0], le=BD_LNG_RANGE[1], description="Longitude for fields unknown to the server")


@router.get("/farms/{farm_id}/weather", response_model=ClimateOverviewOut)
@router.get("/fields/{farm_id}/climate", response_model=ClimateOverviewOut)
async def get_farm_weather(
    farm_id: str,
    lat: Optional[float] = LatQuery,
    lng: Optional[float] = LngQuery,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    f_lat, f_lng = resolve_farm_coords(farm_id, db, current_user, lat, lng)
    return await weather_service.get_climate_overview(farm_id, f_lat, f_lng)


@router.get("/farms/{farm_id}/climate-risks", response_model=List[ClimateRiskOut])
async def get_farm_climate_risks(
    farm_id: str,
    lat: Optional[float] = LatQuery,
    lng: Optional[float] = LngQuery,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    f_lat, f_lng = resolve_farm_coords(farm_id, db, current_user, lat, lng)
    overview = await weather_service.get_climate_overview(farm_id, f_lat, f_lng)
    return overview.risks
