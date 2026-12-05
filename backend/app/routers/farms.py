import uuid
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.farm import CropCycle, Farm
from app.models.observation import FieldObservation
from app.models.user import User
from app.schemas.farm import (
    CropCycleCreate,
    CropCycleOut,
    FarmCreate,
    FarmOut,
    FarmUpdate,
)
from app.schemas.observation import LocalizedText, ObservationCreate, ObservationOut
from app.security import get_current_user, get_optional_user
from app.services.activity import record_activity
from app.services.farm_access import SAMPLE_FARMS, find_sample_farm, get_accessible_farm
from app.services.geo import district_center

router = APIRouter(prefix="/farms", tags=["Farms"])


def farm_to_out(f: Farm) -> FarmOut:
    return FarmOut(
        id=f.id,
        name=f.name,
        nameBn=f.name_bn,
        crop=f.crop,
        districtId=f.district_id,
        lat=f.lat,
        lng=f.lng,
        areaAcres=f.area_acres,
        plantingDate=f.planting_date,
        notes=f.notes,
        sample=f.sample,
        createdAt=f.created_at.isoformat() if isinstance(f.created_at, datetime) else str(f.created_at),
    )


def _coordinates(district_id: str, name: str):
    """District centre plus a small name-based offset so fields in one district do not overlap.
    Locations are approximate (district level), not surveyed boundaries."""
    lat, lng, bn_name = district_center(district_id)
    offset_lat = ((len(name) % 7) - 3) * 0.015
    offset_lng = ((len(name) % 5) - 2) * 0.015
    return round(lat + offset_lat, 4), round(lng + offset_lng, 4), bn_name


def _cycle_out(c: CropCycle) -> CropCycleOut:
    return CropCycleOut(
        id=c.id,
        farmId=c.farm_id,
        season=c.season,
        crop=c.crop,
        startDate=c.start_date,
        endDate=c.end_date,
        expectedYieldTons=c.expected_yield_tons,
        actualYieldTons=c.actual_yield_tons,
        status=c.status,
        createdAt=c.created_at.isoformat(),
    )


@router.get("", response_model=List[FarmOut])
def list_farms(
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if current_user:
        farms = db.query(Farm).filter(Farm.user_id == current_user.id).order_by(Farm.created_at.desc()).all()
        if farms:
            return [farm_to_out(f) for f in farms]
    # Guests (and accounts with no fields yet) see the clearly-marked sample fields.
    return [FarmOut(**sf) for sf in SAMPLE_FARMS]


@router.post("", response_model=FarmOut, status_code=status.HTTP_201_CREATED)
def create_farm(
    payload: FarmCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lat, lng, bn_dist = _coordinates(payload.district_id, payload.name)

    farm = Farm(
        id=f"farm_{uuid.uuid4().hex[:12]}",
        user_id=current_user.id,
        name=payload.name,
        name_bn=f"{payload.name} ({bn_dist})",
        crop=payload.crop,
        district_id=payload.district_id,
        lat=lat,
        lng=lng,
        area_acres=payload.area_acres,
        planting_date=payload.planting_date,
        notes=payload.notes,
        sample=False,
    )
    db.add(farm)
    db.flush()

    db.add(CropCycle(
        farm_id=farm.id,
        season="aman" if payload.crop == "rice" else "rabi",
        crop=payload.crop,
        start_date=payload.planting_date,
        status="active",
    ))
    record_activity(
        db,
        user_id=current_user.id,
        farm_id=farm.id,
        kind="farm",
        text_en=f"Added field “{farm.name}”",
        text_bn=f"নতুন জমি যোগ হয়েছে: “{farm.name}”",
    )

    db.commit()
    db.refresh(farm)
    return farm_to_out(farm)


@router.get("/{farm_id}", response_model=FarmOut)
def get_farm(
    farm_id: str,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    sample = find_sample_farm(farm_id)
    if sample:
        return FarmOut(**sample)
    return farm_to_out(get_accessible_farm(farm_id, current_user, db))


@router.patch("/{farm_id}", response_model=FarmOut)
def update_farm(
    farm_id: str,
    payload: FarmUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = db.query(Farm).filter(Farm.id == farm_id, Farm.user_id == current_user.id).first()
    if not farm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Field not found")

    changes = payload.model_dump(exclude_unset=True, exclude_none=True)
    for field in ("name", "crop", "area_acres", "planting_date", "notes"):
        if field in changes:
            setattr(farm, field, changes[field])
    if "district_id" in changes:
        farm.district_id = changes["district_id"]
    if "district_id" in changes or "name" in changes:
        farm.lat, farm.lng, bn_dist = _coordinates(farm.district_id, farm.name)
        farm.name_bn = f"{farm.name} ({bn_dist})"

    farm.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(farm)
    return farm_to_out(farm)


@router.delete("/{farm_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_farm(
    farm_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = db.query(Farm).filter(Farm.id == farm_id, Farm.user_id == current_user.id).first()
    if farm:
        db.delete(farm)
        db.commit()
    # Idempotent: sample fields and already-deleted fields also return 204.
    return None


@router.get("/{farm_id}/cycles", response_model=List[CropCycleOut])
def get_crop_cycles(
    farm_id: str,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    sample = find_sample_farm(farm_id)
    if sample:
        return [CropCycleOut(
            id=f"cycle_{farm_id}",
            farmId=farm_id,
            season="aman" if sample["crop"] == "rice" else "rabi",
            crop=sample["crop"],
            startDate=sample["planting_date"],
            endDate=None,
            expectedYieldTons=None,
            actualYieldTons=None,
            status="active",
            createdAt=sample["created_at"],
        )]
    farm = get_accessible_farm(farm_id, current_user, db)
    return [_cycle_out(c) for c in db.query(CropCycle).filter(CropCycle.farm_id == farm.id).all()]


@router.post("/{farm_id}/cycles", response_model=CropCycleOut, status_code=status.HTTP_201_CREATED)
def create_crop_cycle(
    farm_id: str,
    payload: CropCycleCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = db.query(Farm).filter(Farm.id == farm_id, Farm.user_id == current_user.id).first()
    if not farm:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Field not found")

    cycle = CropCycle(
        farm_id=farm.id,
        season=payload.season,
        crop=payload.crop,
        start_date=payload.start_date,
        end_date=payload.end_date,
        expected_yield_tons=payload.expected_yield_tons,
        status="active",
    )
    db.add(cycle)
    db.commit()
    db.refresh(cycle)
    return _cycle_out(cycle)


def _observation_out(o: FieldObservation) -> ObservationOut:
    return ObservationOut(
        id=o.id,
        farmId=o.farm_id,
        date=o.date,
        kind=o.kind,
        title=LocalizedText(en=o.title_en, bn=o.title_bn),
        detail=LocalizedText(en=o.detail_en, bn=o.detail_bn or o.detail_en) if o.detail_en else None,
    )


@router.get("/{farm_id}/observations", response_model=List[ObservationOut])
def get_observations(
    farm_id: str,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    if find_sample_farm(farm_id):
        # Sample fields show clearly-labelled illustrative entries.
        return [
            ObservationOut(
                id="obs_sample_1",
                farmId=farm_id,
                date="2026-11-15",
                kind="scan",
                title=LocalizedText(en="Leaf check completed (sample)", bn="পাতার পরীক্ষা সম্পন্ন (নমুনা)"),
                detail=LocalizedText(en="Illustrative entry for the sample field", bn="নমুনা জমির উদাহরণ তথ্য"),
                sample=True,
            ),
            ObservationOut(
                id="obs_sample_2",
                farmId=farm_id,
                date="2026-11-10",
                kind="weather",
                title=LocalizedText(en="Rain event recorded (sample)", bn="বৃষ্টিপাত রেকর্ড (নমুনা)"),
                detail=LocalizedText(en="Illustrative entry for the sample field", bn="নমুনা জমির উদাহরণ তথ্য"),
                sample=True,
            ),
        ]
    farm = get_accessible_farm(farm_id, current_user, db)
    rows = (
        db.query(FieldObservation)
        .filter(FieldObservation.farm_id == farm.id)
        .order_by(FieldObservation.created_at.desc())
        .all()
    )
    return [_observation_out(o) for o in rows]


@router.post("/{farm_id}/observations", response_model=ObservationOut, status_code=status.HTTP_201_CREATED)
def add_observation(
    farm_id: str,
    payload: ObservationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = get_accessible_farm(farm_id, current_user, db)
    obs = FieldObservation(
        farm_id=farm.id,
        user_id=current_user.id,
        date=payload.date,
        kind=payload.kind,
        title_en=payload.title_en,
        title_bn=payload.title_bn,
        detail_en=payload.detail_en,
        detail_bn=payload.detail_bn,
    )
    db.add(obs)
    record_activity(
        db,
        user_id=current_user.id,
        farm_id=farm.id,
        kind="note",
        text_en=f"Observation added to {farm.name}",
        text_bn=f"{farm.name}-এ পর্যবেক্ষণ যোগ হয়েছে",
    )
    db.commit()
    db.refresh(obs)
    return _observation_out(obs)
