from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.ratelimit import advisor_limiter
from app.schemas.advisory import AdvisoryQuestion, AdvisorReplyOut, AdvisorStatusOut
from app.security import get_optional_user
from app.services.activity import record_activity
from app.services.advisory_service import advisory_service

router = APIRouter(tags=["Farm Advisor"])


@router.get("/advisor/status", response_model=AdvisorStatusOut)
def advisor_status():
    """Whether answers are AI-written (grounded in the knowledge base) or knowledge-base entries."""
    return advisory_service.status()


@router.post("/advisor/ask", response_model=AdvisorReplyOut, dependencies=[Depends(advisor_limiter)])
async def ask_advisor(
    payload: AdvisoryQuestion,
    current_user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    reply = await advisory_service.answer(
        query=payload.query,
        lang=payload.lang,
        crop=payload.crop or "rice",
        days_after_planting=payload.days_after_planting,
    )
    if current_user:
        # Only the fact that a question was asked, never its text.
        record_activity(
            db,
            user_id=current_user.id,
            kind="advisor",
            text_en="Asked the farm advisor a question",
            text_bn="কৃষি পরামর্শককে প্রশ্ন করা হয়েছে",
        )
        db.commit()
    return reply
