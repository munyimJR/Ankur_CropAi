"""The one-click demo farmer: what it creates, how it is isolated, and how it cleans up."""
import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings, settings
from app.database import SessionLocal
from app.models.user import User
from app.schemas.crop_scan import (
    AlternativePrediction,
    CropAnalysisResultOut,
    CropConditionSchema,
    ModelMetadataOut,
)
from app.schemas.observation import LocalizedText
from app.services import demo_account
from app.services.demo_identity import DEMO_EMAIL_DOMAIN, is_demo_email
from app.services.inference_service import inference_engine
from app.models.farm import Farm

API = "/api/v1"


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _demo_login(client):
    r = client.post(f"{API}/auth/demo")
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture(autouse=True)
def _no_leftover_demo_accounts():
    def wipe():
        with SessionLocal() as db:
            for user in db.query(User).filter(User.email.endswith("@" + DEMO_EMAIL_DOMAIN)).all():
                db.delete(user)
            db.commit()
    wipe()
    yield
    wipe()


def _result(scan_id: str, crop: str = "rice") -> CropAnalysisResultOut:
    return CropAnalysisResultOut(
        id=scan_id,
        crop=crop,
        condition=CropConditionSchema(
            id="rice_blast", name=LocalizedText(en="Leaf blast", bn="ব্লাস্ট রোগ"), category="fungal"
        ),
        sampleConfidence=0.93,
        alternatives=[
            AlternativePrediction(
                condition=CropConditionSchema(
                    id="healthy", name=LocalizedText(en="Healthy", bn="সুস্থ"), category="healthy"
                ),
                sampleConfidence=0.04,
            )
        ],
        severity="moderate",
        guidance=[LocalizedText(en="Check the field.", bn="জমি দেখুন।")],
        supportedClasses=[LocalizedText(en="Leaf blast", bn="ব্লাস্ট রোগ")],
        model=ModelMetadataOut(name="test-model", version="1"),
        analyzedAt=datetime.now(timezone.utc).isoformat(),
        isDemo=False,
        safetyNotice="Guidance only.",
    )


# ---- what a demo login gives you -------------------------------------------------------------


def test_demo_login_creates_a_flagged_farmer_with_fields_and_notes(client):
    body = _demo_login(client)
    user = body["user"]
    headers = _auth(body["accessToken"])

    assert user["isDemo"] is True
    assert user["role"] == "farmer"
    assert is_demo_email(user["email"])
    assert client.get(f"{API}/auth/me", headers=headers).json()["isDemo"] is True

    farms = client.get(f"{API}/farms", headers=headers).json()
    assert [f["crop"] for f in farms].count("rice") == 1 and len(farms) == 3
    assert all(f["sample"] is False for f in farms)  # real rows the person can use, not guest samples

    rice = next(f for f in farms if f["crop"] == "rice")
    notes = client.get(f"{API}/farms/{rice['id']}/observations", headers=headers).json()
    assert len(notes) == 3
    assert any("drainage" in n["title"]["en"].lower() for n in notes)
    cycles = client.get(f"{API}/farms/{rice['id']}/cycles", headers=headers).json()
    assert cycles and cycles[0]["status"] == "active"


def test_each_click_is_a_separate_account(client):
    a, b = _demo_login(client), _demo_login(client)
    assert a["user"]["id"] != b["user"]["id"] and a["user"]["email"] != b["user"]["email"]
    a_farms = client.get(f"{API}/farms", headers=_auth(a["accessToken"])).json()
    b_farms = client.get(f"{API}/farms", headers=_auth(b["accessToken"])).json()
    assert {f["id"] for f in a_farms}.isdisjoint({f["id"] for f in b_farms})
    # and one demo visitor cannot reach another's field
    r = client.get(f"{API}/farms/{b_farms[0]['id']}/cycles", headers=_auth(a["accessToken"]))
    assert r.status_code == 404


def test_the_demo_account_cannot_be_signed_into_with_a_password(client):
    email = _demo_login(client)["user"]["email"]
    for guess in ("password", "Farmer!Pass123", email):
        r = client.post(f"{API}/auth/login", json={"email": email, "password": guess})
        assert r.status_code == 401


def test_a_demo_account_can_delete_itself_like_any_other(client):
    headers = _auth(_demo_login(client)["accessToken"])
    assert client.delete(f"{API}/auth/me", headers=headers).status_code == 204
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401


# ---- switching it on and off ------------------------------------------------------------------


def test_options_and_route_follow_the_setting(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_LOGIN_ENABLED", True)
    assert client.get(f"{API}/auth/options").json() == {"demoLogin": True}

    monkeypatch.setattr(settings, "DEMO_LOGIN_ENABLED", False)
    assert client.get(f"{API}/auth/options").json() == {"demoLogin": False}
    assert client.post(f"{API}/auth/demo").status_code == 404


def test_production_does_not_offer_it_unless_asked():
    assert Settings(ENVIRONMENT="development", DEMO_LOGIN_ENABLED=None).demo_login_enabled is True
    assert Settings(ENVIRONMENT="production", DEMO_LOGIN_ENABLED=None).demo_login_enabled is False
    assert Settings(ENVIRONMENT="production", DEMO_LOGIN_ENABLED=True).demo_login_enabled is True
    assert Settings(ENVIRONMENT="development", DEMO_LOGIN_ENABLED=False).demo_login_enabled is False


def test_demo_logins_are_rate_limited(client, monkeypatch):
    from app import ratelimit

    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(ratelimit.demo_limiter, "limit", 2)
    assert client.post(f"{API}/auth/demo").status_code == 201
    assert client.post(f"{API}/auth/demo").status_code == 201
    third = client.post(f"{API}/auth/demo")
    assert third.status_code == 429 and "Retry-After" in third.headers


# ---- nobody can pose as a demo account --------------------------------------------------------


def test_the_demo_address_range_cannot_be_registered(client):
    r = client.post(f"{API}/auth/register", json={
        "email": f"fake-{uuid.uuid4().hex[:6]}@{DEMO_EMAIL_DOMAIN}",
        "password": "Farmer!Pass123",
        "name": "Not A Demo",
        "districtId": "bogura",
        "areaUnit": "acre",
    })
    assert r.status_code == 422


def test_ordinary_users_are_not_flagged_as_demo(client, make_user):
    _headers, user = make_user()
    assert user["isDemo"] is False


# ---- clean-up ---------------------------------------------------------------------------------


def _age(user_id: str, hours: float):
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == user_id).one()
        user.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=hours)
        db.commit()


def test_expired_demo_accounts_are_removed_with_their_data_and_nothing_else(client, make_user):
    old = _demo_login(client)
    fresh = _demo_login(client)
    _age(old["user"]["id"], settings.DEMO_ACCOUNT_TTL_HOURS + 1)

    # An old ordinary account and an old admin that happens to use a demo-looking address are untouchable.
    _headers, ordinary = make_user()
    _age(ordinary["id"], 24 * 30)
    with SessionLocal() as db:
        admin = User(
            email=f"boss-{uuid.uuid4().hex[:6]}@{DEMO_EMAIL_DOMAIN}",
            hashed_password="x",
            role="admin",
            created_at=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30),
        )
        db.add(admin)
        db.commit()
        admin_id = admin.id

    # The next demo login does the clean-up.
    _demo_login(client)

    assert client.get(f"{API}/auth/me", headers=_auth(old["accessToken"])).status_code == 401
    assert client.get(f"{API}/auth/me", headers=_auth(fresh["accessToken"])).status_code == 200
    with SessionLocal() as db:
        assert db.query(User).filter(User.id == old["user"]["id"]).first() is None
        assert db.query(Farm).filter(Farm.user_id == old["user"]["id"]).count() == 0
        assert db.query(User).filter(User.id == ordinary["id"]).first() is not None
        assert db.query(User).filter(User.id == admin_id).first() is not None


def test_the_cap_removes_the_oldest_demo_accounts_first(client, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_MAX_ACCOUNTS", 3)
    made = [_demo_login(client) for _ in range(5)]
    with SessionLocal() as db:
        alive = {u.id for u in db.query(User).filter(User.email.endswith("@" + DEMO_EMAIL_DOMAIN)).all()}
    assert len(alive) == 3
    assert made[-1]["user"]["id"] in alive  # the newest (the person demoing right now) always survives
    assert made[0]["user"]["id"] not in alive


# ---- scan history is real or absent -----------------------------------------------------------


def _bundle(tmp_path, entries):
    (tmp_path / "manifest.json").write_text(json.dumps(entries), encoding="utf-8")
    return tmp_path


def test_no_bundled_photos_means_no_scans_rather_than_made_up_ones(client, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "DEMO_LEAVES_DIR", tmp_path / "missing")
    headers = _auth(_demo_login(client)["accessToken"])
    farms = client.get(f"{API}/farms", headers=headers).json()
    for farm in farms:
        assert client.get(f"{API}/farms/{farm['id']}/crop-scans", headers=headers).json() == []


def test_bundled_photos_are_analysed_by_the_model_and_listed(client, monkeypatch, tmp_path):
    directory = _bundle(tmp_path, [{"file": "rice1.jpg", "crop": "rice"}])
    (directory / "rice1.jpg").write_bytes(b"\xff\xd8 not a real jpeg, the model is stubbed")
    seen = []

    def fake_predict(path, crop):
        seen.append((path.name, crop))
        return _result(f"scan_{uuid.uuid4().hex[:12]}", crop)

    monkeypatch.setattr(settings, "DEMO_LEAVES_DIR", directory)
    monkeypatch.setattr(inference_engine, "predict", fake_predict)

    headers = _auth(_demo_login(client)["accessToken"])
    assert seen == [("rice1.jpg", "rice")]
    farms = client.get(f"{API}/farms", headers=headers).json()
    rice = next(f for f in farms if f["crop"] == "rice")
    scans = client.get(f"{API}/farms/{rice['id']}/crop-scans", headers=headers).json()
    assert len(scans) == 1
    assert scans[0]["condition"]["id"] == "rice_blast"
    assert scans[0]["isDemo"] is False  # it is the model's genuine output on a genuine photo


def test_a_broken_photo_or_missing_model_never_blocks_the_login(client, monkeypatch, tmp_path):
    directory = _bundle(tmp_path, [
        {"file": "a.jpg", "crop": "rice"},
        {"file": "../outside.jpg", "crop": "rice"},
        {"file": "gone.jpg", "crop": "rice"},
    ])
    (directory / "a.jpg").write_bytes(b"x")
    (tmp_path.parent / "outside.jpg").write_bytes(b"x")

    def boom(path, crop):
        raise RuntimeError("model not loaded")

    monkeypatch.setattr(settings, "DEMO_LEAVES_DIR", directory)
    monkeypatch.setattr(inference_engine, "predict", boom)
    body = _demo_login(client)  # still 201
    headers = _auth(body["accessToken"])
    farms = client.get(f"{API}/farms", headers=headers).json()
    assert len(farms) == 3  # the rest of the account was created normally


def test_the_manifest_cannot_make_the_server_read_outside_the_demo_folder(client, monkeypatch, tmp_path):
    directory = _bundle(tmp_path, [{"file": "../secret.jpg", "crop": "rice"}])
    (tmp_path.parent / "secret.jpg").write_bytes(b"x")
    calls = []
    monkeypatch.setattr(settings, "DEMO_LEAVES_DIR", directory)
    monkeypatch.setattr(inference_engine, "predict", lambda path, crop: calls.append(path))
    _demo_login(client)
    assert calls == []


def test_a_corrupt_manifest_is_ignored(client, monkeypatch, tmp_path):
    (tmp_path / "manifest.json").write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(settings, "DEMO_LEAVES_DIR", tmp_path)
    assert _demo_login(client)["user"]["isDemo"] is True


def test_seeding_helper_reports_nothing_without_a_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DEMO_LEAVES_DIR", tmp_path)
    with SessionLocal() as db:
        assert demo_account._seed_scans(db, user=None, farms=[], now=datetime.now(timezone.utc)) == 0


# ---- the photos that ship with the app ------------------------------------------------------------

SHIPPED = settings.DEMO_LEAVES_DIR  # the default: what a real deployment bundles
REPO = SHIPPED.parents[3]  # backend/app/data/demo_leaves -> repo root


def test_the_shipped_demo_photos_are_decodable_credited_and_for_a_crop_with_a_demo_field():
    from PIL import Image

    from app.services.farm_access import SAMPLE_FARMS

    entries = json.loads((SHIPPED / "manifest.json").read_text(encoding="utf-8"))
    assert entries, "the manifest lists no photos"
    credits = (SHIPPED / "CREDITS.md").read_text(encoding="utf-8")
    for entry in entries:
        assert entry["license"] and entry["source"].startswith("https://commons.wikimedia.org/")
        assert entry["file"] in credits, f"{entry['file']} has no row in CREDITS.md"
        # A scan with no matching field would be saved but never shown anywhere.
        assert entry["crop"] in {f["crop"] for f in SAMPLE_FARMS}, f"the demo farmer has no {entry['crop']} field"
        with Image.open(SHIPPED / entry["file"]) as im:
            im.verify()
    on_disk = {p.name for p in SHIPPED.glob("*.webp")}
    assert on_disk == {e["file"] for e in entries}, "photos and manifest disagree"


def test_the_demo_farmer_gets_the_models_real_answers_on_the_shipped_photos(client):
    """These are the model's genuine outputs. If a new model changes them, this fails so that the demo
    story (and the wording on the sample leaves) gets re-checked rather than silently going stale."""
    headers = _auth(_demo_login(client)["accessToken"])
    farms = client.get(f"{API}/farms", headers=headers).json()
    potato = next(f for f in farms if f["crop"] == "potato")
    scans = client.get(f"{API}/farms/{potato['id']}/crop-scans", headers=headers).json()
    assert len(scans) == 2
    for scan in scans:
        assert scan["isDemo"] is False
        # The model reads potato late blight as tomato late blight (same pathogen); Ankur flags the crop mismatch.
        assert scan["lowConfidence"] is True and scan["lowConfidenceReason"] == "crop_mismatch"


# What the Check Crop page tells people each sample leaf will do (src/lib/sampleLeaves.ts).
SAMPLE_LEAF_BEHAVIOUR = {
    "tomato-late-blight-1.webp": ("tomato", "confident", "cond_tomato_late_blight"),
    "potato-late-blight-1.webp": ("potato", "withheld", "crop_mismatch"),
    "maize-leaf-blight-1.webp": ("maize", "withheld", "low_score"),
}


@pytest.mark.parametrize("name", sorted(SAMPLE_LEAF_BEHAVIOUR))
def test_each_sample_leaf_does_what_the_page_says_it_does(name):
    crop, kind, expected = SAMPLE_LEAF_BEHAVIOUR[name]
    result = inference_engine.predict(REPO / "public" / "photos" / "samples" / name, crop=crop)
    if kind == "confident":
        assert not result.lowConfidence and result.condition.id == expected
    else:
        assert result.lowConfidence and result.lowConfidenceReason == expected


def test_the_rice_sample_leaf_ends_in_no_confident_match():
    result = inference_engine.predict(REPO / "public" / "photos" / "leaf.webp", crop="rice")
    assert result.lowConfidence


def test_every_sample_leaf_in_the_page_is_credited():
    credits = json.loads((REPO / "public" / "photos" / "credits.json").read_text(encoding="utf-8"))
    credited = {c["file"] for c in credits}
    for name in SAMPLE_LEAF_BEHAVIOUR:
        assert f"samples/{name}" in credited, f"{name} has no entry in public/photos/credits.json"
