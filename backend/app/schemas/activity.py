from typing import Literal, Optional

from pydantic import BaseModel

from app.schemas.observation import LocalizedText


class ActivityOut(BaseModel):
    id: str
    at: str  # ISO 8601 in UTC, with an explicit offset, so every browser reads the same moment
    kind: Literal["farm", "scan", "note", "alert", "advisor"]
    text: LocalizedText
    farmId: Optional[str] = None
