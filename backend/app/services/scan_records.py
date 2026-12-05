"""Saving an analysed photo's result as a scan record (used by uploads and by the demo account)."""
import json
from datetime import datetime
from typing import Optional, Tuple

from sqlalchemy.orm import Session

from app.models.crop_scan import CropScan
from app.schemas.crop_scan import CropAnalysisResultOut


def scan_activity_text(result: CropAnalysisResultOut) -> Tuple[str, str]:
    """English and Bangla wording for the dashboard feed. A flagged result (no confident match, or a photo
    that looks like a different crop) is described as "no confident diagnosis" rather than by its closest
    name, so the feed never reads as a diagnosis that Ankur itself withheld."""
    if result.lowConfidence:
        return "Crop check: no confident diagnosis", "ফসল যাচাই: নিশ্চিত রোগনির্ণয় পাওয়া যায়নি"
    return f"Crop check: {result.condition.name.en}", f"ফসল যাচাই: {result.condition.name.bn}"


def save_scan(
    db: Session,
    result: CropAnalysisResultOut,
    *,
    crop: str,
    user_id: Optional[str],
    farm_id: Optional[str],
    image_path: str,
    size_bytes: Optional[int],
    created_at: Optional[datetime] = None,
) -> CropScan:
    """Add (not commit) the record. `image_path` is "" when the photo is not kept."""
    extra = {"created_at": created_at} if created_at is not None else {}
    scan = CropScan(
        id=result.id,
        user_id=user_id,
        farm_id=farm_id,
        crop=crop,
        image_path=image_path,
        original_filename=None,
        file_size_bytes=size_bytes,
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
        **extra,
    )
    db.add(scan)
    return scan
