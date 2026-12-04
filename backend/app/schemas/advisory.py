from typing import List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field

class AdvisoryQuestion(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    query: str = Field(..., min_length=1, max_length=500)
    crop: Optional[str] = Field("rice", max_length=32)
    farm_id: Optional[str] = Field(None, alias="farmId", max_length=64)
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
