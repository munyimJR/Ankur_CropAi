from fastapi import APIRouter, Depends

from app.ratelimit import advisor_limiter
from app.schemas.advisory import AdvisoryQuestion, AdvisorReplyOut, AdvisorStatusOut
from app.services.advisory_service import advisory_service

router = APIRouter(tags=["Farm Advisor"])


@router.get("/advisor/status", response_model=AdvisorStatusOut)
def advisor_status():
    """Whether answers are AI-written (grounded in the knowledge base) or knowledge-base entries."""
    return advisory_service.status()


@router.post("/advisor/ask", response_model=AdvisorReplyOut, dependencies=[Depends(advisor_limiter)])
async def ask_advisor(payload: AdvisoryQuestion):
    return await advisory_service.answer(
        query=payload.query,
        lang=payload.lang,
        crop=payload.crop or "rice",
        days_after_planting=payload.days_after_planting,
    )
