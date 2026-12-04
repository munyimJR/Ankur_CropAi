"""Occlusion-sensitivity explanations ("where the model looked")."""
import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from app.config import settings
from app.services.inference_service import (
    ModelSession,
    UnsupportedCropError,
    inference_engine,
)

from conftest import API

BLAST = 1  # rice_mobilenetv3 label order: bacterial_leaf_blight, blast, healthy, other


def white_leaf(size=(300, 240)) -> Image.Image:
    # Pure white normalises to non-zero in every channel, so a zeroed (mean-coloured) patch is
    # distinguishable from untouched pixels.
    return Image.new("RGB", size, (255, 255, 255))


def _scored_by_region(monkeypatch, region=(0, 56, 0, 56), base=0.05, gain=0.9):
    """Replace the model with one whose BLAST score is the fraction of an 'evidence region' that
    is still untouched. Covering that region (and only that region) must lower the score."""
    r0, r1, c0, c1 = region

    def to_probs(scores):
        scores = np.asarray(scores, dtype=np.float64)
        rest = (1.0 - scores) / 3.0
        out = np.stack([rest, scores, rest, rest], axis=1)
        return out

    def many(self, tensors, chunk=16):
        sub = tensors[:, :, r0:r1, c0:c1]
        frac = (sub != 0).mean(axis=(1, 2, 3))
        return to_probs(base + gain * frac)

    def single(self, tensor):
        return many(self, tensor)[0]

    monkeypatch.setattr(ModelSession, "predict_probs_many", many)
    monkeypatch.setattr(ModelSession, "predict_probs", single)


def test_heatmap_finds_the_region_the_score_depends_on(monkeypatch):
    _scored_by_region(monkeypatch)
    out = inference_engine.explain(white_leaf(), "rice")

    grid = np.array(out.grid)
    assert grid.shape == (8, 8) and out.gridSize == 8
    assert grid.min() >= 0.0 and grid.max() == pytest.approx(1.0)
    peak_row, peak_col = np.unravel_index(grid.argmax(), grid.shape)
    assert peak_row <= 1 and peak_col <= 1                      # the top-left evidence region
    assert grid[3:, :].max() == 0.0 and grid[:, 3:].max() == 0.0  # nothing elsewhere mattered
    assert out.peakDrop == pytest.approx(0.9, abs=0.02)         # covering it removes ~all of the gain
    assert out.diffuse is False
    assert out.target.id == "rice_blast" and out.modelId == "rice_mobilenetv3"
    assert out.method == "occlusion" and out.cropFraction == pytest.approx(0.875)


def test_heatmap_follows_the_evidence_to_a_different_corner(monkeypatch):
    _scored_by_region(monkeypatch, region=(168, 224, 168, 224))
    grid = np.array(inference_engine.explain(white_leaf(), "rice").grid)
    peak_row, peak_col = np.unravel_index(grid.argmax(), grid.shape)
    assert peak_row >= 6 and peak_col >= 6
    assert grid[:5, :].max() == 0.0 and grid[:, :5].max() == 0.0


def test_a_model_that_ignores_the_image_gives_a_diffuse_blank_map(monkeypatch):
    _scored_by_region(monkeypatch, gain=0.0)
    out = inference_engine.explain(white_leaf(), "rice")
    assert out.diffuse is True and out.peakDrop == 0.0
    assert np.array(out.grid).max() == 0.0


def test_abstained_results_explain_the_closest_candidate_and_say_so(monkeypatch):
    _scored_by_region(monkeypatch, base=0.05, gain=0.5)  # BLAST tops out at 0.55 < 0.999 threshold
    out = inference_engine.explain(white_leaf(), "rice")
    assert out.abstained is True
    assert out.target.id == "rice_blast"  # still the closest named candidate


def test_a_confident_diagnosis_is_not_marked_abstained(monkeypatch):
    def probs(self, _t):
        return np.array([0.0003, 0.9995, 0.0001, 0.0001])

    def many(self, tensors, chunk=16):
        return np.tile(np.array([0.0003, 0.9995, 0.0001, 0.0001]), (len(tensors), 1))

    monkeypatch.setattr(ModelSession, "predict_probs", probs)
    monkeypatch.setattr(ModelSession, "predict_probs_many", many)
    out = inference_engine.explain(white_leaf(), "rice")
    assert out.abstained is False and out.targetScore == pytest.approx(0.9995, abs=1e-3)


def test_unsupported_crops_cannot_be_explained():
    with pytest.raises(UnsupportedCropError):
        inference_engine.explain(white_leaf(), "wheat")


# --------------------------------------------------------------------------- batching
def test_batched_probabilities_match_one_at_a_time():
    rice = inference_engine.models["rice_mobilenetv3"]
    rng = np.random.default_rng(0)
    batch = rng.normal(size=(5, 3, 224, 224)).astype(np.float32)
    many = rice.predict_probs_many(batch, chunk=2)
    assert many.shape == (5, 4)
    assert many.sum(axis=1) == pytest.approx(np.ones(5))
    for i in range(5):
        assert many[i] == pytest.approx(rice.predict_probs(batch[i:i + 1]), abs=1e-4)


def test_batch_falls_back_for_models_with_a_fixed_batch_size():
    session = ModelSession.__new__(ModelSession)
    session.model_id, session.input_name, session.output_name, session.temperature = "fixed", "input", "logits", 1.0
    calls = []

    def run(_outputs, feed):
        x = feed["input"]
        calls.append(len(x))
        if len(x) != 1:
            raise RuntimeError("expected batch size 1")
        return [np.array([[1.0, 2.0, 3.0]])]

    session.session = SimpleNamespace(run=run)
    probs = session.predict_probs_many(np.zeros((4, 3, 8, 8), dtype=np.float32), chunk=4)
    assert probs.shape == (4, 3) and calls[0] == 4 and calls[1:] == [1, 1, 1, 1]


# ------------------------------------------------------------------------------- HTTP
def jpeg_bytes(color=(60, 130, 70), size=(320, 240)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


def test_explain_endpoint_returns_a_normalised_grid(client, upload_dir):
    before = set(upload_dir.iterdir())
    r = client.post(f"{API}/crop-scans/explain", files={"image": ("leaf.jpg", jpeg_bytes(), "image/jpeg")},
                    data={"crop": "rice"})
    assert r.status_code == 200, r.text
    body = r.json()
    grid = np.array(body["grid"])
    assert grid.shape == (8, 8) and 0.0 <= grid.min() and grid.max() <= 1.0
    assert body["modelId"] == "rice_mobilenetv3" and body["cropFraction"] == 0.875
    assert set(upload_dir.iterdir()) == before, "explained photos must not be stored"


def test_explain_endpoint_rejects_bad_input(client):
    ok = {"image": ("leaf.jpg", jpeg_bytes(), "image/jpeg")}
    assert client.post(f"{API}/crop-scans/explain", files=ok, data={"crop": "wheat"}).status_code == 422
    assert client.post(f"{API}/crop-scans/explain", files=ok, data={"crop": "../x"}).status_code == 422
    assert client.post(f"{API}/crop-scans/explain", files={"image": ("n.txt", b"hi", "text/plain")},
                       data={"crop": "rice"}).status_code == 415
    assert client.post(f"{API}/crop-scans/explain", files={"image": ("e.jpg", b"", "image/jpeg")},
                       data={"crop": "rice"}).status_code == 400


def test_explain_endpoint_is_rate_limited(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    files = lambda: {"image": ("leaf.jpg", jpeg_bytes(), "image/jpeg")}  # noqa: E731
    for _ in range(10):
        assert client.post(f"{API}/crop-scans/explain", files=files(), data={"crop": "rice"}).status_code == 200
    assert client.post(f"{API}/crop-scans/explain", files=files(), data={"crop": "rice"}).status_code == 429


def test_explain_route_does_not_shadow_scan_lookup(client):
    assert client.get(f"{API}/crop-scans/explain").status_code in (404, 405)
    assert client.get(f"{API}/crop-scans/scan_missing").status_code == 404


# ---------------------------------------------------------------------- memory: batch size
class _RecordingSession:
    """Wraps a real ONNX session and records how many images each forward pass receives."""

    def __init__(self, inner):
        self._inner, self.batch_sizes = inner, []

    def run(self, outputs, feed):
        self.batch_sizes.append(len(next(iter(feed.values()))))
        return self._inner.run(outputs, feed)

    def __getattr__(self, name):
        return getattr(self._inner, name)


def test_explanation_batches_are_capped_so_peak_memory_stays_small(monkeypatch):
    rice = inference_engine.models["rice_mobilenetv3"]
    recorder = _RecordingSession(rice.session)
    monkeypatch.setattr(rice, "session", recorder)
    monkeypatch.setattr(settings, "EXPLAIN_BATCH_SIZE", 4)
    inference_engine.explain(white_leaf(), "rice")
    sizes = recorder.batch_sizes
    assert sizes[0] == 1                      # the baseline pass on the original photo
    assert max(sizes[1:]) == 4                # 49 occluded copies in batches of at most 4
    assert sum(sizes[1:]) == 49 and len(sizes[1:]) == 13


def test_batch_size_changes_memory_not_the_answer(monkeypatch):
    img = white_leaf()
    monkeypatch.setattr(settings, "EXPLAIN_BATCH_SIZE", 1)
    small = inference_engine.explain(img, "rice")
    monkeypatch.setattr(settings, "EXPLAIN_BATCH_SIZE", 16)
    large = inference_engine.explain(img, "rice")
    assert np.array(small.grid) == pytest.approx(np.array(large.grid), abs=1e-3)
    assert small.peakDrop == pytest.approx(large.peakDrop, abs=1e-3)
