from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class LocalizedText(BaseModel):
    en: str
    bn: str


ObservationKind = Literal["satellite", "scan", "note", "weather", "task"]


class ObservationCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    kind: ObservationKind = "note"
    title_en: str = Field(..., min_length=1, max_length=200, alias="titleEn")
    title_bn: str = Field(..., min_length=1, max_length=200, alias="titleBn")
    detail_en: Optional[str] = Field(None, max_length=1000, alias="detailEn")
    detail_bn: Optional[str] = Field(None, max_length=1000, alias="detailBn")


class ObservationOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    farm_id: str = Field(..., alias="farmId")
    date: str
    kind: str
    title: LocalizedText
    detail: Optional[LocalizedText] = None
    sample: bool = False


class ActivityItemOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    at: str
    kind: str
    text: LocalizedText
