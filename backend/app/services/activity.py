"""A person's own activity feed: what they did in Ankur (added a field, checked a leaf, wrote a note, asked
the advisor). One row per event, private to the person, trimmed so it cannot grow without bound. The
dashboard reads it back through GET /activity, so it only ever shows things that really happened."""
from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from app.models.observation import ActivityLog

MAX_PER_USER = 100
_TEXT_MAX = 255  # the column's width


def _fit(text: str) -> str:
    return text if len(text) <= _TEXT_MAX else text[: _TEXT_MAX - 1] + "…"


def record_activity(
    db: Session,
    *,
    user_id: str,
    kind: str,
    text_en: str,
    text_bn: str,
    farm_id: Optional[str] = None,
    created_at: Optional[datetime] = None,
) -> None:
    """Add (not commit) one event, and drop the person's oldest events beyond MAX_PER_USER."""
    extra = {"created_at": created_at} if created_at is not None else {}
    db.add(ActivityLog(
        user_id=user_id, farm_id=farm_id, kind=kind,
        text_en=_fit(text_en), text_bn=_fit(text_bn), **extra,
    ))
    db.flush()
    stale = (
        db.query(ActivityLog.id)
        .filter(ActivityLog.user_id == user_id)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .offset(MAX_PER_USER)
        .all()
    )
    if stale:
        db.query(ActivityLog).filter(ActivityLog.id.in_([row[0] for row in stale])).delete(synchronize_session=False)


def recent_activity(db: Session, user_id: str, limit: int) -> List[ActivityLog]:
    return (
        db.query(ActivityLog)
        .filter(ActivityLog.user_id == user_id)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(limit)
        .all()
    )
