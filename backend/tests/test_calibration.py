"""Inference decision logic: shipped calibration, abstention, crop mismatch, preprocessing."""
import io
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from app.services.inference_service import (
    DEFAULT_ACTIVE_MODELS,
    InferenceEngine,
    ModelSession,
    inference_engine,
)

from conftest import API


@pytest.fixture
def leaf(tmp_path):
    path = tmp_path / "leaf.jpg"
    Image.new("RGB", (300, 220), color=(60, 130, 70)).save(path, format="JPEG")
    return path


def _patch_probs(monkeypatch, per_model):
    """Make ModelSession.predict_probs return the given distribution for each model id."""
    def fake(self, _tensor):
        return np.array(per_model[self.model_id], dtype=np.float64)
    monkeypatch.setattr(ModelSession, "predict_probs", fake)


def _effnet_probs(spec: dict) -> list:
    """A valid distribution: the named classes get their mass, the rest is spread evenly."""
    labels = inference_engine.models["plantvillage_efficientnetv2"].labels
    index = {name: i for i, name in labels.items()}
    assert sum(spec.values()) <= 1.0
    others = len(labels) - len(spec)
    probs = np.full(len(labels), (1.0 - sum(spec.values())) / others)
    for name, value in spec.items():
        probs[index[name]] = value
    return probs.tolist()


# ------------------------------------------------------------ calibration is loaded and used
def test_rice_calibration_loaded_from_config():
    rice = inference_engine.models["rice_mobilenetv3"]
    assert rice.temperature == pytest.approx(0.6396)
    assert rice.calibration["threshold"] == pytest.approx(0.91)
    assert rice.calibration["blast_threshold"] == pytest.approx(0.999)
    assert rice.calibration["blb_threshold"] == pytest.approx(0.955)
    assert rice.crop_pct == pytest.approx(0.875)
    assert rice.interpolation == "bicubic"


def test_models_without_calibration_keep_neutral_defaults():
    eff = inference_engine.models["plantvillage_efficientnetv2"]
    assert eff.temperature == 1.0 and eff.calibration == {}


def test_temperature_scaling_sharpens_probabilities():
    rice = inference_engine.models["rice_mobilenetv3"]
    logits = np.array([2.0, 1.0, 0.0, -1.0])
    expected = np.exp(logits / rice.temperature) / np.exp(logits / rice.temperature).sum()
    fake_session = SimpleNamespace(run=lambda *_a, **_k: [logits.reshape(1, -1)])
    original = rice.session
    try:
        rice.session = fake_session
        probs = rice.predict_probs(np.zeros((1, 3, 224, 224), dtype=np.float32))
    finally:
        rice.session = original
    assert probs == pytest.approx(expected)
    assert probs[0] > np.exp(logits)[0] / np.exp(logits).sum()  # sharper than T=1


# ------------------------------------------------------------------------- rice decisions
RICE = "rice_mobilenetv3"  # label order: bacterial_leaf_blight, blast, healthy, other


def test_confident_blast_is_reported(monkeypatch, leaf):
    _patch_probs(monkeypatch, {RICE: [0.0003, 0.9995, 0.0001, 0.0001]})
    res = inference_engine.predict(leaf, "rice")
    assert res.condition.id == "rice_blast"
    assert res.lowConfidence is False and res.lowConfidenceReason is None
    assert res.sampleConfidence == pytest.approx(0.9995, abs=1e-3)
    assert res.severity == "moderate"


def test_blast_below_its_threshold_becomes_unclassified(monkeypatch, leaf):
    _patch_probs(monkeypatch, {RICE: [0.03, 0.95, 0.01, 0.01]})
    res = inference_engine.predict(leaf, "rice")
    assert res.condition.id == "crop_unclassified"
    assert res.lowConfidence is True and res.lowConfidenceReason == "below_threshold"
    assert res.severity == "unknown"
    assert res.alternatives[0].condition.id == "rice_blast"  # closest candidate is still shown
    assert res.sampleConfidence == pytest.approx(0.95)       # ...with its own score
    assert "no diagnosis" in res.safetyNotice


def test_model_other_class_is_unclassified_even_when_confident(monkeypatch, leaf):
    _patch_probs(monkeypatch, {RICE: [0.01, 0.01, 0.01, 0.97]})
    res = inference_engine.predict(leaf, "rice")
    assert res.condition.id == "crop_unclassified"
    assert res.lowConfidenceReason == "model_other"
    assert res.sampleConfidence < 0.1  # NOT 97%: that was confidence in "other"


def test_confident_healthy_is_reported(monkeypatch, leaf):
    _patch_probs(monkeypatch, {RICE: [0.01, 0.01, 0.97, 0.01]})
    res = inference_engine.predict(leaf, "rice")
    assert res.condition.id == "crop_healthy"
    assert res.severity == "none" and res.lowConfidence is False


def test_decide_margin_rule_with_custom_calibration():
    session = ModelSession.__new__(ModelSession)
    session.labels = {0: "a", 1: "b", 2: "other"}
    session.calibration = {"threshold": 0.4, "margin": 0.2}
    close = session.decide(np.array([0.45, 0.43, 0.12]))
    assert close.abstain and close.reason == "ambiguous"
    clear = session.decide(np.array([0.70, 0.20, 0.10]))
    assert not clear.abstain and clear.label == "a"
    low = session.decide(np.array([0.35, 0.10, 0.05]))
    assert low.abstain and low.reason == "below_threshold"


def test_decide_without_calibration_only_abstains_on_other():
    session = ModelSession.__new__(ModelSession)
    session.labels = {0: "a", 1: "other"}
    session.calibration = {}
    assert not session.decide(np.array([0.51, 0.49])).abstain
    assert session.decide(np.array([0.2, 0.8])).reason == "model_other"


# ------------------------------------------------------------------ multi-crop (PlantVillage)
EFF = "plantvillage_efficientnetv2"


def test_confident_in_crop_prediction(monkeypatch, leaf):
    _patch_probs(monkeypatch, {EFF: _effnet_probs({"Potato___Early_blight": 0.95})})
    res = inference_engine.predict(leaf, "potato")
    assert res.condition.id == "potato_early_blight" or "early" in res.condition.name.en.lower()
    assert res.lowConfidence is False
    assert all(a.condition.id.startswith("potato") or "potato" in a.condition.id for a in res.alternatives)


def test_selected_crop_with_negligible_score_is_not_diagnosed(monkeypatch, leaf):
    """A 1% 'Tomato early blight' used to be shown as the diagnosis; now it is unclassified."""
    # Mass is spread over other species, so neither a cross-crop match (>=60%) nor any tomato
    # class (>=40%) stands out.
    spread = {"Apple___Black_rot": 0.3, "Grape___Black_rot": 0.3, "Corn_(maize)___Common_rust_": 0.3,
              "Tomato___Early_blight": 0.01}
    _patch_probs(monkeypatch, {EFF: _effnet_probs(spread)})
    res = inference_engine.predict(leaf, "tomato")
    assert res.condition.id == "crop_unclassified"
    assert res.lowConfidenceReason == "low_score"
    assert res.lowConfidence is True


def test_confident_match_to_a_different_crop_is_flagged(monkeypatch, leaf):
    _patch_probs(monkeypatch, {EFF: _effnet_probs({"Tomato___Late_blight": 0.9})})
    res = inference_engine.predict(leaf, "potato")
    assert res.lowConfidenceReason == "crop_mismatch" and res.lowConfidence is True
    assert "different crop" in res.safetyNotice
    assert "late blight" in res.condition.name.en.lower()


def test_a_middling_score_is_withheld_rather_than_shown_as_a_diagnosis(monkeypatch, leaf):
    """Non-leaf photos were being labelled with diseases at 0.42-0.56; those must not be reported."""
    _patch_probs(monkeypatch, {EFF: _effnet_probs({"Tomato___Late_blight": 0.50, "Tomato___Early_blight": 0.20})})
    res = inference_engine.predict(leaf, "tomato")
    assert res.condition.id == "crop_unclassified" and res.lowConfidenceReason == "low_score"
    assert res.alternatives[0].condition.id == "cond_tomato_late_blight"  # still offered as unconfirmed

    _patch_probs(monkeypatch, {EFF: _effnet_probs({"Tomato___Late_blight": 0.80, "Tomato___Early_blight": 0.10})})
    shown = inference_engine.predict(leaf, "tomato")
    assert shown.lowConfidence is False and "late blight" in shown.condition.name.en.lower()


# --------------------------------------------------------------------------- coverage API
def test_coverage_endpoint_reflects_real_models(client):
    r = client.get(f"{API}/crop-scans/coverage")
    assert r.status_code == 200
    by_crop = {c["crop"]: c for c in r.json()}
    assert set(by_crop) == {"rice", "potato", "jute", "wheat", "maize", "mustard", "tomato", "tea"}

    assert by_crop["rice"]["supported"] and by_crop["rice"]["modelId"] == "rice_mobilenetv3"
    rice_names = [c["en"] for c in by_crop["rice"]["classes"]]
    assert "Leaf blast" in rice_names and "Bacterial leaf blight" in rice_names
    assert not any("No confident match" in n for n in rice_names)  # 'other' is not a disease

    assert len(by_crop["potato"]["classes"]) == 3
    assert len(by_crop["tomato"]["classes"]) == 10
    for crop in ("wheat", "jute", "mustard", "tea"):
        assert by_crop[crop]["supported"] is False and by_crop[crop]["classes"] == []


# ---------------------------------------------------------------------------- preprocessing
def test_preprocess_shape_and_normalisation():
    rice = inference_engine.models["rice_mobilenetv3"]
    tensor = rice.preprocess(Image.new("RGB", (640, 360), color=(255, 255, 255)))
    assert tensor.shape == (1, 3, 224, 224) and tensor.dtype == np.float32
    expected_r = (1.0 - rice.mean[0]) / rice.std[0]
    assert tensor[0, 0, 100, 100] == pytest.approx(expected_r, rel=1e-4)


def test_preprocess_uses_crop_pct_from_config():
    rice = inference_engine.models["rice_mobilenetv3"]
    gradient = Image.fromarray(np.tile(np.arange(256, dtype=np.uint8), (256, 1)))
    with_pct = rice.preprocess(gradient.convert("RGB"))
    original = rice.crop_pct
    try:
        rice.crop_pct = 1.0
        without_pct = rice.preprocess(gradient.convert("RGB"))
    finally:
        rice.crop_pct = original
    assert not np.allclose(with_pct, without_pct)  # 0.875 crops tighter than 1.0


def test_preprocess_honours_exif_rotation():
    rice = inference_engine.models["rice_mobilenetv3"]
    raw = Image.new("RGB", (60, 30), (255, 0, 0))
    raw.paste((0, 0, 255), (30, 0, 60, 30))  # left red, right blue
    exif = Image.Exif()
    exif[0x0112] = 6  # camera says: rotate 90 degrees clockwise to display
    buf = io.BytesIO()
    raw.save(buf, format="JPEG", quality=100, subsampling=0, exif=exif.tobytes())
    buf.seek(0)

    tagged = rice.preprocess(Image.open(buf))
    upright = rice.preprocess(raw.transpose(Image.Transpose.ROTATE_270))
    assert np.abs(tagged - upright).mean() < 0.15
    assert np.abs(tagged - rice.preprocess(raw)).mean() > 1.0  # the rotation really changed the tensor


# --------------------------------------------------------------------------- engine registry
def _fake_engine(models: dict, active: dict) -> InferenceEngine:
    engine = InferenceEngine.__new__(InferenceEngine)
    engine.models = {k: SimpleNamespace(is_ready=lambda: True, labels={}) for k in models}
    engine.active_models = dict(active)
    return engine


def test_removing_a_custom_model_restores_defaults_or_unmaps():
    engine = _fake_engine(
        {"rice_mobilenetv3": 1, "plantvillage_efficientnetv2": 1, "custom_wheat": 1, "custom_rice": 1},
        {**DEFAULT_ACTIVE_MODELS, "wheat": "custom_wheat", "rice": "custom_rice"},
    )
    assert engine.remove_model("custom_rice")
    assert engine.active_models["rice"] == "rice_mobilenetv3"       # default restored
    assert engine.remove_model("custom_wheat")
    assert "wheat" not in engine.active_models                       # no silent wrong-crop fallback
    assert not engine.supports_crop("wheat")
    assert not engine.remove_model("never_existed")
