from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.geo import is_known_district, normalize_district

CropName = Literal["rice", "potato", "jute", "wheat", "maize", "mustard", "tomato", "tea"]
SeasonName = Literal["aus", "aman", "boro", "rabi", "kharif1", "kharif2", "yearRound"]
_DATE = r"^\d{4}-\d{2}-\d{2}$"


def _check_district(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not is_known_district(value):
        raise ValueError("Unknown district")
    return normalize_district(value)


class FarmCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(..., min_length=2, max_length=60)
    crop: CropName = "rice"
    district_id: str = Field(..., alias="districtId", max_length=64)
    area_acres: float = Field(..., gt=0, le=500, alias="areaAcres")
    planting_date: str = Field(..., pattern=_DATE, alias="plantingDate")
    notes: Optional[str] = Field(None, max_length=280)

    _district = field_validator("district_id")(_check_district)


class FarmUpdate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    name: Optional[str] = Field(None, min_length=2, max_length=60)
    crop: Optional[CropName] = None
    district_id: Optional[str] = Field(None, alias="districtId", max_length=64)
    area_acres: Optional[float] = Field(None, gt=0, le=500, alias="areaAcres")
    planting_date: Optional[str] = Field(None, pattern=_DATE, alias="plantingDate")
    notes: Optional[str] = Field(None, max_length=280)

    _district = field_validator("district_id")(_check_district)


class FarmOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: str
    name: str
    name_bn: Optional[str] = Field(None, alias="nameBn")
    crop: str
    district_id: str = Field(..., alias="districtId")
    lat: float
    lng: float
    area_acres: float = Field(..., alias="areaAcres")
    planting_date: str = Field(..., alias="plantingDate")
    notes: Optional[str] = None
    sample: Optional[bool] = False
    created_at: str = Field(..., alias="createdAt")


class CropCycleCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    season: SeasonName
    crop: CropName
    start_date: str = Field(..., pattern=_DATE, alias="startDate")
    end_date: Optional[str] = Field(None, pattern=_DATE, alias="endDate")
    expected_yield_tons: Optional[float] = Field(None, ge=0, le=1000, alias="expectedYieldTons")


class CropCycleOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: str
    farm_id: str = Field(..., alias="farmId")
    season: str
    crop: str
    start_date: str = Field(..., alias="startDate")
    end_date: Optional[str] = Field(None, alias="endDate")
    expected_yield_tons: Optional[float] = Field(None, alias="expectedYieldTons")
    actual_yield_tons: Optional[float] = Field(None, alias="actualYieldTons")
    status: str
    created_at: str = Field(..., alias="createdAt")
