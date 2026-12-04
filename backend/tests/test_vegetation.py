"""Sentinel-2 vegetation: cloud masking, scene selection, caching, failures and access control.
All provider traffic is mocked; a live run against Planetary Computer is a manual check."""
import asyncio
import io
import json

import httpx
import numpy as np
import pytest

from app.config import settings
from app.schemas.vegetation import VegetationSnapshotOut
from app.services.satellite_service import (
    GRID,
    MAX_SCENES,
    PIXELS,
    SatelliteUnavailable,
    cover_class,
    satellite_service,
    summarise_scene,
    trend_of,
)

from conftest import API

SIZE = PIXELS


def raster(ndvi, scl, mask=255.0):
    ndvi = np.full((SIZE, SIZE), ndvi, dtype=np.float64) if np.isscalar(ndvi) else ndvi
    scl = np.full((SIZE, SIZE), scl, dtype=np.float64) if np.isscalar(scl) else scl
    mask = np.full((SIZE, SIZE), mask, dtype=np.float64) if np.isscalar(mask) else mask
    return np.stack([ndvi, scl, mask])


def npy_bytes(arr) -> bytes:
    buf = io.BytesIO()
    np.save(buf, arr)
    return buf.getvalue()


# --------------------------------------------------------------------- masking and summary
def test_cloudy_pixels_are_excluded_not_averaged_in():
    ndvi = np.full((SIZE, SIZE), 0.7)
    scl = np.full((SIZE, SIZE), 4.0)
    ndvi[:, SIZE // 2:] = 0.0      # a cloud reads as ~0 NDVI and would drag the mean down...
    scl[:, SIZE // 2:] = 9.0       # ...but the scene classification flags it
    snap = summarise_scene(raster(ndvi, scl), "S2A_TEST", "2026-11-29", 40.0)
    assert snap is not None
    assert snap.meanIndex == pytest.approx(0.7, abs=1e-3)
    assert snap.clearFraction == pytest.approx(0.5, abs=0.01)
    assert snap.grid[0][0] == pytest.approx(0.7) and snap.grid[0][GRID - 1] is None
    assert len(snap.grid) == GRID and all(len(r) == GRID for r in snap.grid)


@pytest.mark.parametrize("bad_class", [0, 1, 3, 6, 8, 9, 10, 11])
def test_unusable_scene_classes_are_masked(bad_class):
    scl = np.full((SIZE, SIZE), 4.0)
    scl[: SIZE // 2] = bad_class   # half the area is unusable
    ndvi = np.where(scl == 4.0, 0.5, 0.95)
    snap = summarise_scene(raster(ndvi, scl), "S2A_TEST", "2026-11-29", 5.0)
    assert snap is not None and snap.meanIndex == pytest.approx(0.5, abs=1e-3)


def test_provider_nodata_mask_is_respected():
    mask = np.full((SIZE, SIZE), 255.0)
    mask[: SIZE // 2] = 0.0
    snap = summarise_scene(raster(0.6, 4.0, mask), "S2A_TEST", "2026-11-29", 5.0)
    assert snap is not None and snap.clearFraction == pytest.approx(0.5, abs=0.01)


def test_mostly_cloudy_scenes_are_dropped():
    scl = np.full((SIZE, SIZE), 9.0)
    scl[:5] = 4.0  # ~10% clear
    assert summarise_scene(raster(0.6, scl), "S2A_TEST", "2026-11-29", 70.0) is None


def test_unexpected_raster_shapes_are_rejected():
    with pytest.raises(SatelliteUnavailable):
        summarise_scene(np.zeros((SIZE, SIZE)), "S2A_TEST", "2026-11-29", 0.0)


def test_cover_classes_and_trend():
    assert [cover_class(v) for v in (0.05, 0.25, 0.45, 0.75)] == ["bare", "sparse", "moderate", "dense"]

    def snap(mean):
        return VegetationSnapshotOut(date="2026-01-01", sceneId="x", meanIndex=mean, cover="sparse",
                                     grid=[], clearFraction=1, sceneCloudCover=0)
    assert trend_of([snap(0.2)]) == "unknown"
    assert trend_of([snap(0.2), snap(0.4)]) == "rising"
    assert trend_of([snap(0.5), snap(0.3)]) == "falling"
    assert trend_of([snap(0.30), snap(0.32)]) == "steady"


# ------------------------------------------------------------------------ mocked provider
def feature(item, date, cloud):
    return {"id": item, "properties": {"datetime": f"{date}T04:41:39Z", "eo:cloud_cover": cloud}}


class Provider:
    """Mock STAC + Data API. `rasters` maps item id -> ndarray (or raw bytes / an Exception)."""

    def __init__(self, features, rasters):
        self.features, self.rasters = features, rasters
        self.searches, self.data_requests = 0, []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/search"):
            self.searches += 1
            self.last_search = json.loads(request.content)
            return httpx.Response(200, json={"features": self.features})
        if "/item/bbox/" in request.url.path:
            self.data_requests.append(request)
            payload = self.rasters[request.url.params["item"]]
            if isinstance(payload, Exception):
                raise payload
            return httpx.Response(200, content=payload if isinstance(payload, bytes) else npy_bytes(payload))
        return httpx.Response(404)


@pytest.fixture(autouse=True)
def _clean_satellite_state():
    satellite_service.clear_cache()
    satellite_service._transport = None
    yield
    satellite_service.clear_cache()
    satellite_service._transport = None


def install(provider):
    satellite_service._transport = httpx.MockTransport(provider)
    return provider


def run(coro):
    return asyncio.run(coro)


def clear_scene(value):
    return raster(value, 4.0)


def test_scenes_are_ordered_oldest_to_newest_and_duplicates_collapsed():
    provider = install(Provider(
        [feature("N3", "2026-11-29", 1), feature("N3b", "2026-11-29", 2),  # same day, overlapping tile
         feature("N2", "2026-11-20", 3), feature("N1", "2026-11-10", 4)],
        {"N3": clear_scene(0.6), "N2": clear_scene(0.4), "N1": clear_scene(0.2)},
    ))
    out = run(satellite_service.get_vegetation("farm_sample_bogura", 24.86, 89.36))
    assert out.status == "ok" and out.isDemo is False
    assert [s.date for s in out.snapshots] == ["2026-11-10", "2026-11-20", "2026-11-29"]
    assert [s.meanIndex for s in out.snapshots] == [0.2, 0.4, 0.6]
    assert out.trend == "rising"
    assert len(provider.data_requests) == 3  # the duplicate day's second tile was never fetched
    assert "Copernicus" in out.attribution and "not its exact boundary" in out.note
    assert out.areaMeters > 1000 and out.resolutionMeters == 10


def test_requests_ask_for_cloud_masked_ndvi_for_the_right_place():
    provider = install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.3)}))
    run(satellite_service.get_vegetation("f", 24.86, 89.36))

    search = provider.last_search
    assert search["collections"] == ["sentinel-2-l2a"]
    assert search["query"] == {"eo:cloud_cover": {"lt": 60}}
    assert search["sortby"][0] == {"field": "datetime", "direction": "desc"}

    req = provider.data_requests[0]
    assert req.url.path.endswith(f"/{PIXELS}x{PIXELS}.npy")
    params = req.url.params.multi_items()
    assert [v for k, v in params if k == "assets"] == ["B04", "B08", "SCL"]
    assert dict(params)["expression"] == "(B08-B04)/(B08+B04);SCL"
    assert dict(params)["item"] == "N1" and dict(params)["asset_as_band"] == "true"
    minx, miny, maxx, maxy = (float(v) for v in req.url.path.split("/item/bbox/")[1].split("/")[0].split(","))
    assert minx < 89.36 < maxx and miny < 24.86 < maxy


def test_at_most_five_scenes_are_returned():
    feats = [feature(f"I{i}", f"2026-11-{i + 1:02d}", 1) for i in range(8)]
    install(Provider(feats, {f"I{i}": clear_scene(0.3) for i in range(8)}))
    out = run(satellite_service.get_vegetation("f", 24.86, 89.36))
    assert len(out.snapshots) == MAX_SCENES
    assert out.snapshots[-1].date == "2026-11-08"  # the most recent ones are kept


def test_results_are_cached_and_shared_between_fields_at_one_place():
    provider = install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.3)}))
    first = run(satellite_service.get_vegetation("farm_a", 24.86, 89.36))
    second = run(satellite_service.get_vegetation("farm_b", 24.86, 89.36))
    assert provider.searches == 1 and len(provider.data_requests) == 1
    assert first.farmId == "farm_a" and second.farmId == "farm_b"
    run(satellite_service.get_vegetation("farm_c", 22.70, 90.37))  # a different place is a new lookup
    assert provider.searches == 2


def test_concurrent_requests_for_one_place_make_one_provider_round_trip():
    provider = install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.3)}))

    async def burst():
        return await asyncio.gather(*[satellite_service.get_vegetation(f"f{i}", 24.86, 89.36) for i in range(4)])

    results = run(burst())
    assert len(results) == 4 and provider.searches == 1


def test_cache_expires(monkeypatch):
    provider = install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.3)}))
    run(satellite_service.get_vegetation("f", 24.86, 89.36))
    monkeypatch.setattr(settings, "VEGETATION_CACHE_TTL_SECONDS", 0)
    run(satellite_service.get_vegetation("f", 24.86, 89.36))
    assert provider.searches == 2


def test_only_cloudy_scenes_means_no_clear_scenes_not_fake_data():
    cloudy = raster(0.0, 9.0)
    install(Provider([feature("C1", "2026-11-10", 55), feature("C2", "2026-11-12", 58)], {"C1": cloudy, "C2": cloudy}))
    out = run(satellite_service.get_vegetation("f", 24.86, 89.36))
    assert out.status == "no_clear_scenes" and out.snapshots == [] and out.trend == "unknown"


def test_no_scenes_at_all_is_no_clear_scenes():
    install(Provider([], {}))
    assert run(satellite_service.get_vegetation("f", 24.86, 89.36)).status == "no_clear_scenes"


def test_one_failing_scene_does_not_lose_the_others():
    install(Provider(
        [feature("OK", "2026-11-10", 4), feature("BAD", "2026-11-12", 4), feature("JUNK", "2026-11-14", 4)],
        {"OK": clear_scene(0.3), "BAD": httpx.ReadTimeout("slow"), "JUNK": b"not a numpy file"},
    ))
    out = run(satellite_service.get_vegetation("f", 24.86, 89.36))
    assert out.status == "ok" and [s.sceneId for s in out.snapshots] == ["OK"]


def test_all_scenes_failing_raises_unavailable_and_is_not_cached():
    install(Provider([feature("A", "2026-11-10", 4)], {"A": httpx.ConnectError("down")}))
    with pytest.raises(SatelliteUnavailable):
        run(satellite_service.get_vegetation("f", 24.86, 89.36))
    assert satellite_service._cache == {}


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(500, json={}),
    lambda r: httpx.Response(200, text="<html>not json</html>"),
])
def test_search_failures_raise_unavailable(handler):
    satellite_service._transport = httpx.MockTransport(handler)
    with pytest.raises(SatelliteUnavailable):
        run(satellite_service.get_vegetation("f", 24.86, 89.36))


def test_search_connection_failure_raises_unavailable():
    def down(request):
        raise httpx.ConnectError("refused", request=request)

    satellite_service._transport = httpx.MockTransport(down)
    with pytest.raises(SatelliteUnavailable):
        run(satellite_service.get_vegetation("f", 24.86, 89.36))


# ------------------------------------------------------------------------------ HTTP layer
def test_endpoint_serves_sample_fields_without_signing_in(client):
    install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.5)}))
    r = client.get(f"{API}/farms/farm_sample_bogura/vegetation")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["farmId"] == "farm_sample_bogura" and body["status"] == "ok" and body["isDemo"] is False
    assert body["snapshots"][0]["cover"] == "moderate"
    assert len(body["snapshots"][0]["grid"]) == GRID


def test_endpoint_returns_503_when_the_provider_is_down(client):
    satellite_service._transport = httpx.MockTransport(lambda r: httpx.Response(502))
    r = client.get(f"{API}/farms/farm_sample_bogura/vegetation")
    assert r.status_code == 503 and "satellite" in r.json()["detail"].lower()


def test_endpoint_needs_coordinates_for_unknown_fields_and_validates_them(client):
    install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.5)}))
    assert client.get(f"{API}/farms/farm_guest_local/vegetation").status_code == 404
    assert client.get(f"{API}/farms/farm_guest_local/vegetation", params={"lat": 24.0, "lng": 90.0}).status_code == 200
    assert client.get(f"{API}/farms/farm_guest_local/vegetation", params={"lat": 51.5, "lng": -0.1}).status_code == 422


def test_endpoint_hides_other_users_fields(client, make_user, make_farm):
    install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.5)}))
    owner, _ = make_user()
    stranger, _ = make_user()
    fid = make_farm(owner)["id"]
    assert client.get(f"{API}/farms/{fid}/vegetation", headers=owner).status_code == 200
    assert client.get(f"{API}/farms/{fid}/vegetation").status_code == 404
    assert client.get(f"{API}/farms/{fid}/vegetation", headers=stranger).status_code == 404


def test_endpoint_is_rate_limited(client, monkeypatch):
    install(Provider([feature("N1", "2026-11-10", 4)], {"N1": clear_scene(0.5)}))
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    for _ in range(20):
        assert client.get(f"{API}/farms/farm_sample_bogura/vegetation").status_code == 200
    assert client.get(f"{API}/farms/farm_sample_bogura/vegetation").status_code == 429


def test_overview_no_longer_claims_satellite_is_unavailable(client):
    r = client.get(f"{API}/farms/farm_sample_bogura/satellite")
    body = r.json()
    assert r.status_code == 200 and body["available"] is True
    assert "cloudCoverPct" not in body and "unavailable" not in json.dumps(body)
