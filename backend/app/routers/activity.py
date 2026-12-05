from datetime import timezone
from typing import List

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.schemas.activity import ActivityOut
from app.schemas.observation import LocalizedText
from app.security import get_current_user
from app.services.activity import recent_activity

router = APIRouter(tags=["Activity"])


@router.get("/activity", response_model=List[ActivityOut])
def get_activity(
    limit: int = Query(10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """The signed-in person's own recent activity, newest first. Nobody else's, and nothing made up."""
    return [
        ActivityOut(
            id=row.id,
            at=row.created_at.replace(tzinfo=timezone.utc).isoformat(),  # stored as naive UTC
            kind=row.kind,
            text=LocalizedText(en=row.text_en, bn=row.text_bn),
            farmId=row.farm_id,
        )
        for row in recent_activity(db, current_user.id, limit)
    ]
