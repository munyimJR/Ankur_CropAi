from typing import List, Literal, Optional

from pydantic import BaseModel


class VegetationSnapshotOut(BaseModel):
    date: str                                # acquisition date (UTC), YYYY-MM-DD
    sceneId: str                             # Sentinel-2 product id, for traceability
    meanIndex: float                         # mean NDVI over clear land pixels
    cover: Literal["dense", "moderate", "sparse", "bare"]
    grid: List[List[Optional[float]]]        # row-major NDVI; null = cloud, shadow, water or no data
    clearFraction: float                     # share of the area with a usable pixel (0..1)
    sceneCloudCover: float                   # whole-scene cloud cover reported by the provider (%)


class VegetationOut(BaseModel):
    farmId: str
    status: Literal["ok", "no_clear_scenes"]
    isDemo: bool = False
    source: str
    attribution: str
    resolutionMeters: int
    areaMeters: int                          # side of the square area shown
    center: dict                             # {"lat": .., "lng": ..}
    bbox: List[float]                        # [minLng, minLat, maxLng, maxLat]
    trend: Literal["rising", "falling", "steady", "unknown"]
    snapshots: List[VegetationSnapshotOut]   # oldest to newest
    note: str
