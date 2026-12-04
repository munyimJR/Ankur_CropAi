from typing import List, Literal
from pydantic import BaseModel, Field

class YieldPointOut(BaseModel):
    label: str
    value: float

class YieldExpectedOut(BaseModel):
    low: float
    mid: float
    high: float

class YieldOverviewOut(BaseModel):
    crop: str
    season: str
    unit: str = "t/ha"
    history: List[YieldPointOut]
    expected: YieldExpectedOut
    isDemo: bool = True
    modelMethodology: str = "Illustrative baseline (not a trained forecast)"

class ScenarioEstimateInput(BaseModel):
    crop: str = "rice"
    irrigation: Literal["rainfed", "supplemental", "full"] = "supplemental"
    fertilizer: Literal["late", "recommended"] = "recommended"
    sowingShiftDays: int = Field(0, ge=-14, le=14)

class ScenarioEstimateOut(BaseModel):
    projectedYield: float
    baselineYield: float
    differencePercent: float
    factors: List[str]
    isDemo: bool = True
