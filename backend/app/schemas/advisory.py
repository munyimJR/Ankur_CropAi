from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class AdvisoryQuestion(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(..., min_length=1, max_length=500)
    crop: Optional[str] = Field("rice", max_length=32)
    farm_id: Optional[str] = Field(None, alias="farmId", max_length=64)  # accepted, not used
    days_after_planting: Optional[int] = Field(None, ge=0, le=400, alias="daysAfterPlanting")
    lang: Literal["en", "bn"] = "en"


class AdvisorReplyOut(BaseModel):
    id: str
    topic: str
    title: str
    body: str
    bullets: List[str]
    caution: str
    followUps: List[str]
    kind: str = "general"
    sourceCitations: List[str] = []
    # False when no topic in the knowledge base matched the question.
    matched: bool = True
    # "ai": written by a model from retrieved passages. "kb": the knowledge-base entry as written.
    mode: Literal["ai", "kb"] = "kb"
    # Why the AI step was not used (disabled, no_credits, rate_limited, timeout, ...), or null.
    aiStatus: Optional[str] = None
    # Knowledge-base entry ids the answer is based on.
    usedPassages: List[str] = []
    # True only when EVERY entry the answer rests on has been reviewed by a named person.
    reviewed: bool = False
    reviewedBy: List[str] = []


class AdvisorStatusOut(BaseModel):
    aiEnabled: bool
    mode: Literal["ai", "kb"]
    model: Optional[str] = None
    knowledgeEntries: int
    # True only when every entry has been reviewed by a named person.
    reviewed: bool
    reviewedEntries: int = 0
    reviewers: List[str] = []
    note: str
