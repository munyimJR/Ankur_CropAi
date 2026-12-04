from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.observation import LocalizedText


class CropConditionSchema(BaseModel):
    id: str
    name: LocalizedText
    # healthy | fungal | bacterial | viral | pest | nutrient | unknown
    category: str


class AlternativePrediction(BaseModel):
    condition: CropConditionSchema
    sampleConfidence: float


class ModelMetadataOut(BaseModel):
    name: str
    version: str
    mode: str = "api"
    license: Optional[str] = None
    dataset: Optional[str] = None


class CropAnalysisResultOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str
    crop: str
    condition: CropConditionSchema
    # Probability of the reported condition. When no condition is reported (lowConfidence
    # with an abstain reason) it is the score of the closest candidate instead.
    sampleConfidence: float
    alternatives: List[AlternativePrediction]
    severity: str  # none | mild | moderate | high | unknown
    guidance: List[LocalizedText]
    supportedClasses: List[LocalizedText]
    model: ModelMetadataOut
    analyzedAt: str
    isDemo: bool
    safetyNotice: str
    lowConfidence: bool = False
    # model_other | below_threshold | ambiguous | low_score | crop_mismatch | unsupported_crop
    lowConfidenceReason: Optional[str] = None


class CropCoverageOut(BaseModel):
    crop: str
    supported: bool
    modelId: Optional[str] = None
    classes: List[LocalizedText] = []


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    is_accurate: bool = Field(..., alias="isAccurate")
    farmer_notes: Optional[str] = Field(None, max_length=500, alias="farmerNotes")


class FeedbackOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True, from_attributes=True)

    id: str
    scan_id: str = Field(..., alias="scanId")
    is_accurate: bool = Field(..., alias="isAccurate")
    farmer_notes: Optional[str] = Field(None, alias="farmerNotes")
    created_at: str = Field(..., alias="createdAt")
