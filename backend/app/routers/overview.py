from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.ratelimit import vegetation_limiter
from app.routers.weather import LatQuery, LngQuery
from app.schemas.vegetation import VegetationOut
from app.security import get_optional_user
from app.services.farm_access import resolve_farm_coords
from app.services.satellite_service import SatelliteUnavailable, satellite_service
from app.services.weather_service import weather_service

router = APIRouter(tags=["Field Intelligence Overview"])

# Reference evapotranspiration used by the water-balance sketch. A fixed value, not a measurement.
ASSUMED_ET0_MM_PER_DAY = 4.0


@router.get("/farms/{farm_id}/overview")
async def get_farm_overview(
    farm_id: str,
    lat: Optional[float] = LatQuery,
    lng: Optional[float] = LngQuery,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    f_lat, f_lng = resolve_farm_coords(farm_id, db, current_user, lat, lng)
    weather = await weather_service.get_climate_overview(farm_id, f_lat, f_lng)

    # Deliberately simple and transparent: yesterday's rain against an assumed daily
    # evapotranspiration. It is a prompt to look at the field, not an irrigation schedule.
    rain_24h = weather.current.rainMm24h
    balance_deficit = ASSUMED_ET0_MM_PER_DAY - rain_24h

    irrigation_advice = {
        "status": "sufficient" if balance_deficit <= 0 else "irrigate_soon" if balance_deficit > 8.0 else "monitor",
        "balanceDeficitMm": round(balance_deficit, 1),
        "isEstimate": True,
        "disclaimer": (
            f"Rough estimate: recent rainfall (Open-Meteo) against an assumed {ASSUMED_ET0_MM_PER_DAY} mm/day "
            "evapotranspiration. No soil-moisture sensors or pump logs are connected."
        ),
    }

    return {
        "farmId": farm_id,
        "coordinates": {"lat": f_lat, "lng": f_lng},
        "weatherSummary": weather.current,
        "irrigationGuidance": irrigation_advice,
        "satellite": satellite_service.get_field_satellite_status(farm_id, f_lat, f_lng),
        "connectedDomain": "Ankur Precision Farm Core",
        "tagline": "Growing with you.",
    }


@router.get("/farms/{farm_id}/satellite")
def get_satellite_status(
    farm_id: str,
    lat: Optional[float] = LatQuery,
    lng: Optional[float] = LngQuery,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    f_lat, f_lng = resolve_farm_coords(farm_id, db, current_user, lat, lng)
    return satellite_service.get_field_satellite_status(farm_id, f_lat, f_lng)


@router.get(
    "/farms/{farm_id}/vegetation",
    response_model=VegetationOut,
    dependencies=[Depends(vegetation_limiter)],
)
async def get_vegetation(
    farm_id: str,
    lat: Optional[float] = LatQuery,
    lng: Optional[float] = LngQuery,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Real Sentinel-2 NDVI for the area around the field (cloud-masked, last few clear passes)."""
    f_lat, f_lng = resolve_farm_coords(farm_id, db, current_user, lat, lng)
    try:
        return await satellite_service.get_vegetation(farm_id, f_lat, f_lng)
    except SatelliteUnavailable as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
