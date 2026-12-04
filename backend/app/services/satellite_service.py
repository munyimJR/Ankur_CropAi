"""Sentinel-2 vegetation (NDVI) around a field, from Microsoft Planetary Computer.

Data path (anonymous, no account or key):
  1. STAC search for recent Sentinel-2 L2A scenes over the location, lowest cloud first.
  2. For each scene, one request to the Data API that computes NDVI = (B08 - B04) / (B08 + B04)
     and returns it together with the scene-classification band (SCL), as a NumPy array.
  3. Cloud, cloud-shadow, water and no-data pixels are masked using SCL before anything is
     averaged, so a cloudy pass cannot masquerade as a drop in vegetation.

Honest limits, repeated in the response `note`:
  * A field's stored position is district-level, so this is the area AROUND that point, not the
    field's own boundary.
  * NDVI measures greenness, not crop health. Low values are normal before planting and after harvest.
"""
import asyncio
import io
import logging
import math
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np

from app.config import settings
from app.schemas.vegetation import VegetationOut, VegetationSnapshotOut

logger = logging.getLogger(__name__)

PIXELS = 48            # requested raster is PIXELS x PIXELS (about 20 m per pixel over ~1 km)
GRID = 12              # displayed cells per side
HALF_DEGREES = 0.005   # half-width of the area in degrees of latitude (~550 m)
MAX_SCENES = 5
CANDIDATE_SCENES = 8
MIN_CLEAR_FRACTION = 0.4
# Scene Classification Layer values we trust for NDVI: vegetation, not vegetated, unclassified.
SCL_USABLE = (4, 5, 7)
ATTRIBUTION = (
    "Contains modified Copernicus Sentinel data, processed via Microsoft Planetary Computer."
)
NOTE = (
    "Satellite greenness (NDVI) for the area around this field's approximate location, not its exact "
    "boundary. NDVI shows how green the ground is, not whether a crop is healthy: low values are normal "
    "before planting and after harvest."
)
EXPRESSION = "(B08-B04)/(B08+B04);SCL"


class SatelliteUnavailable(Exception):
    """The satellite data provider could not be reached or returned something unusable."""


def cover_class(mean_ndvi: float) -> str:
    if mean_ndvi >= 0.6:
        return "dense"
    if mean_ndvi >= 0.35:
        return "moderate"
    if mean_ndvi >= 0.2:
        return "sparse"
    return "bare"


def bbox_for(lat: float, lng: float) -> List[float]:
    half_lng = HALF_DEGREES / max(math.cos(math.radians(lat)), 0.2)
    return [round(lng - half_lng, 5), round(lat - HALF_DEGREES, 5), round(lng + half_lng, 5), round(lat + HALF_DEGREES, 5)]


def summarise_scene(
    raster: np.ndarray, scene_id: str, date: str, scene_cloud: float
) -> Optional[VegetationSnapshotOut]:
    """Turn the (NDVI, SCL, mask) raster of one scene into a snapshot, or None if too little of
    the area is clear to be trustworthy."""
    if raster.ndim != 3 or raster.shape[0] < 2:
        raise SatelliteUnavailable("unexpected raster shape from the data API")
    ndvi, scl = raster[0], raster[1]
    mask = raster[2] > 0 if raster.shape[0] > 2 else np.ones_like(ndvi, dtype=bool)

    usable = mask & np.isfinite(ndvi) & np.isin(np.rint(scl), SCL_USABLE)
    clear_fraction = float(usable.mean())
    if clear_fraction < MIN_CLEAR_FRACTION:
        return None

    values = np.where(usable, np.clip(ndvi, -0.1, 1.0), np.nan)
    mean = float(np.nanmean(values))

    h, w = values.shape
    step_y, step_x = max(h // GRID, 1), max(w // GRID, 1)
    grid: List[List[Optional[float]]] = []
    for gy in range(GRID):
        row: List[Optional[float]] = []
        for gx in range(GRID):
            block = values[gy * step_y:(gy + 1) * step_y, gx * step_x:(gx + 1) * step_x]
            good = block[np.isfinite(block)]
            row.append(round(float(good.mean()), 3) if good.size >= max(block.size // 2, 1) else None)
        grid.append(row)

    return VegetationSnapshotOut(
        date=date,
        sceneId=scene_id,
        meanIndex=round(mean, 3),
        cover=cover_class(mean),  # type: ignore[arg-type]
        grid=grid,
        clearFraction=round(clear_fraction, 3),
        sceneCloudCover=round(scene_cloud, 1),
    )


def trend_of(snapshots: List[VegetationSnapshotOut]) -> str:
    if len(snapshots) < 2:
        return "unknown"
    delta = snapshots[-1].meanIndex - snapshots[-2].meanIndex
    if delta > 0.05:
        return "rising"
    if delta < -0.05:
        return "falling"
    return "steady"


class SatelliteService:
    def __init__(self) -> None:
        self._cache: Dict[str, Tuple[float, VegetationOut]] = {}
        self._locks: Dict[str, asyncio.Lock] = {}
        self._transport: Optional[httpx.AsyncBaseTransport] = None  # tests inject a mock

    # -------------------------------------------------------------------- provider calls
    async def _search(self, client: httpx.AsyncClient, lat: float, lng: float) -> List[Dict[str, Any]]:
        now = datetime.now(timezone.utc)
        start = now - timedelta(days=settings.VEGETATION_LOOKBACK_DAYS)
        body = {
            "collections": ["sentinel-2-l2a"],
            "bbox": [lng - 0.002, lat - 0.002, lng + 0.002, lat + 0.002],
            "datetime": f"{start:%Y-%m-%dT%H:%M:%SZ}/{now:%Y-%m-%dT%H:%M:%SZ}",
            "query": {"eo:cloud_cover": {"lt": 60}},
            "sortby": [{"field": "datetime", "direction": "desc"}],
            "limit": 25,
        }
        res = await client.post(f"{settings.STAC_API_URL.rstrip('/')}/search", json=body)
        res.raise_for_status()
        features = res.json().get("features", [])
        scenes: List[Dict[str, Any]] = []
        seen_dates = set()
        for f in features:
            date = str(f["properties"]["datetime"])[:10]
            if date in seen_dates:  # overlapping tiles on the same day: one is enough
                continue
            seen_dates.add(date)
            scenes.append({
                "id": f["id"],
                "date": date,
                "cloud": float(f["properties"].get("eo:cloud_cover", 100.0)),
            })
        return scenes[:CANDIDATE_SCENES]

    async def _fetch_scene(
        self, client: httpx.AsyncClient, gate: asyncio.Semaphore, scene: Dict[str, Any], bbox: List[float]
    ) -> Optional[VegetationSnapshotOut]:
        minx, miny, maxx, maxy = bbox
        url = f"{settings.PC_DATA_API_URL.rstrip('/')}/item/bbox/{minx},{miny},{maxx},{maxy}/{PIXELS}x{PIXELS}.npy"
        params = [
            ("collection", "sentinel-2-l2a"),
            ("item", scene["id"]),
            ("assets", "B04"),
            ("assets", "B08"),
            ("assets", "SCL"),
            ("expression", EXPRESSION),
            ("asset_as_band", "true"),
            ("resampling", "nearest"),
        ]
        async with gate:
            res = await client.get(url, params=params)
        res.raise_for_status()
        try:
            raster = np.load(io.BytesIO(res.content), allow_pickle=False)
        except Exception as exc:
            raise SatelliteUnavailable(f"unreadable raster for {scene['id']}: {type(exc).__name__}")
        return summarise_scene(raster, scene["id"], scene["date"], scene["cloud"])

    # ------------------------------------------------------------------------- public API
    async def get_vegetation(self, farm_id: str, lat: float, lng: float) -> VegetationOut:
        key = f"{lat:.3f}:{lng:.3f}"
        cached = self._cache.get(key)
        if cached and time.time() - cached[0] < settings.VEGETATION_CACHE_TTL_SECONDS:
            return cached[1].model_copy(update={"farmId": farm_id})

        lock = self._locks.setdefault(key, asyncio.Lock())
        async with lock:  # concurrent requests for one place share a single provider round-trip
            cached = self._cache.get(key)
            if cached and time.time() - cached[0] < settings.VEGETATION_CACHE_TTL_SECONDS:
                return cached[1].model_copy(update={"farmId": farm_id})
            result = await self._build(farm_id, lat, lng)
            self._store(key, result)
            return result

    async def _build(self, farm_id: str, lat: float, lng: float) -> VegetationOut:
        bbox = bbox_for(lat, lng)
        try:
            async with httpx.AsyncClient(
                timeout=25.0,
                transport=self._transport,
                headers={"User-Agent": "Ankur/1.2 (precision-agriculture demo)"},
            ) as client:
                scenes = await self._search(client, lat, lng)
                gate = asyncio.Semaphore(4)
                outcomes = await asyncio.gather(
                    *[self._fetch_scene(client, gate, s, bbox) for s in scenes], return_exceptions=True
                )
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            logger.warning("Satellite provider search failed: %s", type(exc).__name__)
            raise SatelliteUnavailable("The satellite data service could not be reached.")

        snapshots: List[VegetationSnapshotOut] = []
        failures = 0
        for outcome in outcomes:
            if isinstance(outcome, VegetationSnapshotOut):
                snapshots.append(outcome)
            elif isinstance(outcome, BaseException):
                failures += 1
                logger.warning("Satellite scene skipped: %s", type(outcome).__name__)
        if scenes and not snapshots and failures == len(scenes):
            raise SatelliteUnavailable("The satellite data service returned no usable images.")

        snapshots.sort(key=lambda s: s.date)  # oldest -> newest
        snapshots = snapshots[-MAX_SCENES:]
        return VegetationOut(
            farmId=farm_id,
            status="ok" if snapshots else "no_clear_scenes",
            isDemo=False,
            source="Sentinel-2 L2A, 10 m (Microsoft Planetary Computer)",
            attribution=ATTRIBUTION,
            resolutionMeters=10,
            areaMeters=int(round(HALF_DEGREES * 2 * 111_320)),
            center={"lat": round(lat, 5), "lng": round(lng, 5)},
            bbox=bbox,
            trend=trend_of(snapshots),  # type: ignore[arg-type]
            snapshots=snapshots,
            note=NOTE,
        )

    def _store(self, key: str, result: VegetationOut) -> None:
        self._cache[key] = (time.time(), result)
        overflow = len(self._cache) - settings.VEGETATION_CACHE_MAX_ENTRIES
        if overflow > 0:
            for old in sorted(self._cache, key=lambda k: self._cache[k][0])[:overflow]:
                self._cache.pop(old, None)
                self._locks.pop(old, None)

    def clear_cache(self) -> None:
        self._cache.clear()
        self._locks.clear()

    def get_field_satellite_status(self, farm_id: str, lat: float, lng: float) -> Dict[str, Any]:
        """Capability description used by the overview endpoint. No fabricated imagery details."""
        return {
            "farmId": farm_id,
            "center": {"lat": lat, "lng": lng},
            "provider": "Sentinel-2 L2A via Microsoft Planetary Computer",
            "spatialResolution": "10 m per pixel (bands B04 red, B08 near-infrared)",
            "ndviFormula": "NDVI = (NIR - RED) / (NIR + RED)",
            "available": True,
            "vegetationEndpoint": f"/farms/{farm_id}/vegetation",
            "attribution": ATTRIBUTION,
        }


satellite_service = SatelliteService()
