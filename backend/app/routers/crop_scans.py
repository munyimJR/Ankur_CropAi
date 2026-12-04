import io
import json
import logging
import re
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from PIL import Image
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.crop_scan import CropScan, ScanFeedback
from app.models.farm import Farm
from app.models.observation import ActivityLog
from app.models.user import User
from app.ratelimit import explain_limiter, scan_limiter
from app.schemas.crop_scan import (
    AlternativePrediction,
    CropAnalysisResultOut,
    CropConditionSchema,
    CropCoverageOut,
    ExplainOut,
    FeedbackCreate,
    FeedbackOut,
    ModelMetadataOut,
)
from app.schemas.observation import LocalizedText
from app.security import get_current_user, get_optional_user
from app.services.farm_access import get_accessible_farm
from app.services.inference_service import (
    CROP_NAMES,
    ModelUnavailableError,
    UnsupportedCropError,
    inference_engine,
)
from app.services.uploads import validate_image_bytes

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Crop Guardian Diagnostics"])

_CROP_PATTERN = re.compile(r"^[a-z][a-z_]{1,31}$")


def _clean_crop(crop: str) -> str:
    cleaned = crop.strip().lower()
    if not _CROP_PATTERN.match(cleaned):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Invalid crop name")
    return cleaned


@router.get("/crop-scans/coverage", response_model=List[CropCoverageOut])
def crop_coverage():
    """Which crops the server can analyse right now, and the conditions it can report for each."""
    out: List[CropCoverageOut] = []
    for crop in CROP_NAMES:
        model_id, session = inference_engine.model_for_crop(crop)
        supported = session is not None
        out.append(CropCoverageOut(
            crop=crop,
            supported=supported,
            modelId=model_id if supported else None,
            classes=inference_engine.classes_for_crop(crop) if supported else [],
        ))
    return out


@router.post("/crop-scans/explain", response_model=ExplainOut, dependencies=[Depends(explain_limiter)])
def explain_crop_scan(
    image: UploadFile = File(...),
    crop: str = Form("rice", max_length=32),
):
    """Show where the model found its evidence (occlusion sensitivity). The photo is processed in
    memory and never stored, for guests and signed-in users alike."""
    crop = _clean_crop(crop)
    data = image.file.read(settings.MAX_IMAGE_SIZE_BYTES + 1)
    validated = validate_image_bytes(data, image.content_type)
    try:
        with Image.open(io.BytesIO(validated.data)) as img:
            return inference_engine.explain(img, crop)
    except UnsupportedCropError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No AI model for this crop yet, so there is nothing to explain.",
        )
    except ModelUnavailableError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except Exception:
        logger.exception("Explain error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The explanation could not be completed. Please try another photo.",
        )


@router.post("/crop-scans", response_model=CropAnalysisResultOut, dependencies=[Depends(scan_limiter)])
@router.post("/vision/analyze", response_model=CropAnalysisResultOut, dependencies=[Depends(scan_limiter)])
def analyze_crop_scan(
    image: UploadFile = File(...),
    crop: str = Form("rice", max_length=32),
    farm_id: Optional[str] = Form(None, max_length=64),
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    crop = _clean_crop(crop)
    # Read at most one byte over the limit, so oversized uploads are rejected without
    # buffering the whole body.
    data = image.file.read(settings.MAX_IMAGE_SIZE_BYTES + 1)
    validated = validate_image_bytes(data, image.content_type)

    # Only keep a link to a field the signed-in user actually owns.
    linked_farm_id: Optional[str] = None
    if farm_id and current_user:
        owned = db.query(Farm.id).filter(Farm.id == farm_id, Farm.user_id == current_user.id).first()
        linked_farm_id = owned[0] if owned else None

    # Photos are retained only for signed-in users (their scan history); guest photos are
    # analysed and discarded.
    saved_path = settings.UPLOAD_DIR / f"{uuid.uuid4().hex}{validated.ext}"
    saved_path.write_bytes(validated.data)

    try:
        result = inference_engine.predict(saved_path, crop=crop)
    except ModelUnavailableError as exc:
        saved_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except Exception:
        saved_path.unlink(missing_ok=True)
        logger.exception("Inference error")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The analysis could not be completed. Please try another photo.",
        )

    if current_user:
        stored_path = saved_path.name  # resolved against UPLOAD_DIR, so any mounted volume works
    else:
        saved_path.unlink(missing_ok=True)
        stored_path = ""

    db.add(CropScan(
        id=result.id,
        user_id=current_user.id if current_user else None,
        farm_id=linked_farm_id,
        crop=crop,
        image_path=stored_path,
        original_filename=None,
        file_size_bytes=len(validated.data),
        predicted_class=result.condition.name.en,
        predicted_class_bn=result.condition.name.bn,
        condition_id=result.condition.id,
        category=result.condition.category,
        confidence=result.sampleConfidence,
        severity=result.severity,
        guidance_json=json.dumps([g.model_dump() for g in result.guidance], ensure_ascii=False),
        # A dict (not a bare list) so the low-confidence flag survives a reload. Rows written by
        # older versions hold a bare list and are still readable.
        alternatives_json=json.dumps({
            "alternatives": [a.model_dump() for a in result.alternatives],
            "lowConfidence": result.lowConfidence,
            "reason": result.lowConfidenceReason,
        }, ensure_ascii=False),
        supported_classes_json=json.dumps([s.model_dump() for s in result.supportedClasses], ensure_ascii=False),
        model_name=result.model.name,
        model_version=result.model.version,
        is_demo=False,
        safety_notice=result.safetyNotice,
    ))
    if current_user:
        db.add(ActivityLog(
            user_id=current_user.id,
            farm_id=linked_farm_id,
            kind="scan",
            text_en=f"Crop check: {result.condition.name.en}",
            text_bn=f"ফসল যাচাই: {result.condition.name.bn}",
        ))
    db.commit()
    return result


def _scan_to_result(scan: CropScan) -> CropAnalysisResultOut:
    raw = json.loads(scan.alternatives_json)
    if isinstance(raw, dict):
        alternatives_raw = raw.get("alternatives", [])
        low_confidence = bool(raw.get("lowConfidence", False))
        reason = raw.get("reason")
    else:  # legacy rows
        alternatives_raw = raw
        low_confidence = scan.confidence < settings.LOW_CONFIDENCE_THRESHOLD
        reason = None

    return CropAnalysisResultOut(
        id=scan.id,
        crop=scan.crop,
        condition=CropConditionSchema(
            id=scan.condition_id,
            name=LocalizedText(en=scan.predicted_class, bn=scan.predicted_class_bn),
            category=scan.category,
        ),
        sampleConfidence=scan.confidence,
        alternatives=[AlternativePrediction(**a) for a in alternatives_raw],
        severity=scan.severity,
        guidance=[LocalizedText(**g) for g in json.loads(scan.guidance_json)],
        supportedClasses=[LocalizedText(**s) for s in json.loads(scan.supported_classes_json)],
        model=ModelMetadataOut(name=scan.model_name, version=scan.model_version, mode="api"),
        analyzedAt=scan.created_at.isoformat(),
        isDemo=scan.is_demo,
        safetyNotice=scan.safety_notice,
        lowConfidence=low_confidence,
        lowConfidenceReason=reason,
    )


def _readable_scan(scan_id: str, user: Optional[User], db: Session) -> CropScan:
    """Signed-in users' scans are private to them (and admins). Guest scans have no owner and
    are reachable only by their unguessable 128-bit id."""
    scan = db.query(CropScan).filter(CropScan.id == scan_id).first()
    private = scan is not None and scan.user_id is not None
    if scan is None or (private and (user is None or (scan.user_id != user.id and user.role != "admin"))):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scan record not found")
    return scan


@router.get("/crop-scans/{scan_id}", response_model=CropAnalysisResultOut)
def get_crop_scan(
    scan_id: str,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    return _scan_to_result(_readable_scan(scan_id, current_user, db))


@router.get("/farms/{farm_id}/crop-scans", response_model=List[CropAnalysisResultOut])
def get_farm_scans(
    farm_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = get_accessible_farm(farm_id, current_user, db)
    scans = (
        db.query(CropScan)
        .filter(CropScan.farm_id == farm.id)
        .order_by(CropScan.created_at.desc())
        .limit(20)
        .all()
    )
    return [_scan_to_result(s) for s in scans]


@router.post(
    "/crop-scans/{scan_id}/feedback",
    response_model=FeedbackOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(scan_limiter)],
)
def submit_feedback(
    scan_id: str,
    payload: FeedbackCreate,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    scan = _readable_scan(scan_id, current_user, db)
    fb = ScanFeedback(
        scan_id=scan.id,
        user_id=current_user.id if current_user else None,
        is_accurate=payload.is_accurate,
        farmer_notes=payload.farmer_notes,
    )
    db.add(fb)
    db.commit()
    db.refresh(fb)
    return FeedbackOut(
        id=fb.id,
        scanId=fb.scan_id,
        isAccurate=fb.is_accurate,
        farmerNotes=fb.farmer_notes,
        createdAt=fb.created_at.isoformat(),
    )
