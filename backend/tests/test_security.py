"""Regression tests for the security review findings: privilege escalation, published
credentials, forgeable tokens, broken access control, weak passwords and abuse limits."""
import hashlib
import io
import os

import jwt
import pytest
from PIL import Image

from app.config import settings
from app.database import SessionLocal, seed_initial_data
from app.models.user import User
from app.ratelimit import RateLimiter, login_failures
from app.security import hash_password, needs_rehash, verify_password

from conftest import ADMIN_EMAIL, ADMIN_PASSWORD, API


def _jpeg(color=(40, 140, 60), size=(128, 128)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="JPEG")
    return buf.getvalue()


def _noisy_jpeg(size=(300, 300)) -> bytes:
    """Incompressible content, so the encoded file is reliably large."""
    buf = io.BytesIO()
    Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3)).save(buf, format="JPEG", quality=95)
    return buf.getvalue()


# ----------------------------------------------------------------------- privilege escalation
def test_farmer_cannot_promote_self_to_admin(client, make_user):
    headers, user = make_user()
    assert user["role"] == "farmer"

    r = client.patch(f"{API}/auth/me", json={"role": "admin", "name": "Still Farmer"}, headers=headers)
    assert r.status_code == 200
    assert r.json()["role"] == "farmer"
    assert r.json()["profile"]["name"] == "Still Farmer"

    assert client.get(f"{API}/auth/me", headers=headers).json()["role"] == "farmer"
    r = client.delete(f"{API}/models/some_model", headers=headers)
    assert r.status_code == 403


def test_token_role_claim_is_ignored(client, make_user):
    headers, user = make_user()
    forged = jwt.encode({"sub": user["id"], "role": "admin"}, settings.SECRET_KEY, algorithm="HS256")
    r = client.post(f"{API}/models/rice_mobilenetv3/activate?crop=rice", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 403  # authenticated, but the database says farmer


# ---------------------------------------------------------------------- published credentials
@pytest.mark.parametrize("login,password", [("polash", "2002"), ("polash@ankur.ag", "2002"), ("admin@ankur.ag", "admin123456")])
def test_published_default_credentials_do_not_work(client, login, password):
    r = client.post(f"{API}/auth/login", json={"email": login, "password": password})
    assert r.status_code in (401, 403)
    assert "accessToken" not in r.text


def test_old_default_secret_key_cannot_forge_tokens(client, make_user):
    _, user = make_user()
    forged = jwt.encode(
        {"sub": user["id"]}, "agripilot_bd_production_secure_secret_key_2026_bd", algorithm="HS256"
    )
    r = client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert r.status_code == 401
    assert settings.SECRET_KEY != "agripilot_bd_production_secure_secret_key_2026_bd"


def test_legacy_default_admin_is_disabled_on_startup(client):
    db = SessionLocal()
    try:
        legacy_hash = _legacy_hash("2002")
        db.add(User(email="polash@ankur.ag", hashed_password=legacy_hash, role="admin", is_active=True))
        db.commit()
    finally:
        db.close()

    seed_initial_data()  # what startup runs

    r = client.post(f"{API}/auth/login", json={"email": "polash@ankur.ag", "password": "2002"})
    assert r.status_code in (401, 403)


def _legacy_hash(password: str) -> str:
    salt = "00112233445566778899aabbccddeeff"
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 100_000).hex()
    return f"{salt}${key}"


def test_configured_admin_logs_in_and_password_is_not_reset_on_restart(client, monkeypatch):
    r = client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 200 and r.json()["user"]["role"] == "admin"

    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "SomethingElse!99")
    seed_initial_data()
    r = client.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 200  # the existing password survived a re-seed


# ------------------------------------------------------------------------------ passwords
@pytest.mark.parametrize("password", ["123456", "1234567", "12345678", "password123", "aaaaaaaa"])
def test_weak_passwords_rejected(client, password):
    r = client.post(f"{API}/auth/register", json={
        "email": "weak@example.com", "password": password, "name": "Weak One",
        "districtId": "bogura", "areaUnit": "acre",
    })
    assert r.status_code == 422


def test_legacy_hash_still_verifies_and_is_upgraded_on_login(client):
    email = "legacy.user@example.com"
    db = SessionLocal()
    try:
        db.add(User(email=email, hashed_password=_legacy_hash("OldPassword!1"), role="farmer", is_active=True))
        db.commit()
    finally:
        db.close()

    assert verify_password("OldPassword!1", _legacy_hash("OldPassword!1"))
    assert needs_rehash(_legacy_hash("OldPassword!1"))

    r = client.post(f"{API}/auth/login", json={"email": email, "password": "OldPassword!1"})
    assert r.status_code == 200

    db = SessionLocal()
    try:
        stored = db.query(User).filter(User.email == email).one().hashed_password
    finally:
        db.close()
    assert stored.startswith("pbkdf2_sha256$")
    assert not needs_rehash(stored)


def test_hash_password_uses_unique_salts():
    a, b = hash_password("same-password-1"), hash_password("same-password-1")
    assert a != b
    assert verify_password("same-password-1", a) and not verify_password("wrong", a)


def test_password_reset_is_honest_about_not_being_configured(client):
    r = client.post(f"{API}/auth/password-reset", json={"email": "someone@example.com"})
    assert r.status_code == 501


# ----------------------------------------------------------------------- access control
def test_farm_data_is_private_to_its_owner(client, make_user, make_farm):
    owner, _ = make_user("Owner")
    other, _ = make_user("Other")
    farm = make_farm(owner)
    fid = farm["id"]

    r = client.post(f"{API}/farms/{fid}/observations", headers=owner, json={
        "date": "2026-11-01", "kind": "note", "titleEn": "private note", "titleBn": "গোপন নোট"})
    assert r.status_code == 201

    # Owner can read it back
    r = client.get(f"{API}/farms/{fid}/observations", headers=owner)
    assert r.status_code == 200 and [o["title"]["en"] for o in r.json()] == ["private note"]

    for headers in (None, other):
        kwargs = {"headers": headers} if headers else {}
        assert client.get(f"{API}/farms/{fid}", **kwargs).status_code == 404
        assert client.get(f"{API}/farms/{fid}/observations", **kwargs).status_code == 404
        assert client.get(f"{API}/farms/{fid}/cycles", **kwargs).status_code == 404

    assert client.get(f"{API}/farms/{fid}/crop-scans").status_code == 401
    assert client.get(f"{API}/farms/{fid}/crop-scans", headers=other).status_code == 404

    r = client.post(f"{API}/farms/{fid}/observations", headers=other, json={
        "date": "2026-11-02", "kind": "note", "titleEn": "intruder", "titleBn": "x"})
    assert r.status_code == 404
    assert client.patch(f"{API}/farms/{fid}", headers=other, json={"name": "Hijacked"}).status_code == 404
    client.delete(f"{API}/farms/{fid}", headers=other)
    assert client.get(f"{API}/farms/{fid}", headers=owner).status_code == 200  # still there


def test_admin_can_read_any_farm(client, make_user, make_farm, admin_headers):
    owner, _ = make_user()
    farm = make_farm(owner)
    assert client.get(f"{API}/farms/{farm['id']}", headers=admin_headers).status_code == 200


def test_sample_fields_are_public_and_labelled(client):
    r = client.get(f"{API}/farms/farm_sample_bogura/observations")
    assert r.status_code == 200
    assert all(o["sample"] for o in r.json())
    assert client.get(f"{API}/farms/farm_sample_bogura/cycles").status_code == 200
    assert client.get(f"{API}/farms/not_a_real_farm/observations").status_code == 404


def test_observation_input_is_validated(client, make_user, make_farm):
    headers, _ = make_user()
    fid = make_farm(headers)["id"]
    base = {"date": "2026-11-01", "kind": "note", "titleEn": "ok", "titleBn": "ঠিক"}
    assert client.post(f"{API}/farms/{fid}/observations", headers=headers, json=base).status_code == 201
    for bad in ({"date": "yesterday"}, {"kind": "hack"}, {"titleEn": ""}, {"titleEn": "x" * 201}):
        assert client.post(f"{API}/farms/{fid}/observations", headers=headers, json={**base, **bad}).status_code == 422


def test_scan_ownership_and_guest_privacy(client, make_user, upload_dir):
    owner, _ = make_user()
    files = {"image": ("leaf.jpg", _jpeg(), "image/jpeg")}

    before = set(upload_dir.iterdir())
    guest = client.post(f"{API}/crop-scans", files=files, data={"crop": "rice"})
    assert guest.status_code == 200
    assert set(upload_dir.iterdir()) == before, "guest photos must not be retained"
    gid = guest.json()["id"]
    assert len(gid) > 30  # 128-bit id, not guessable
    assert client.get(f"{API}/crop-scans/{gid}").status_code == 200  # reachable by id

    mine = client.post(f"{API}/crop-scans", files=files, data={"crop": "rice"}, headers=owner)
    assert mine.status_code == 200
    mid = mine.json()["id"]
    assert client.get(f"{API}/crop-scans/{mid}", headers=owner).status_code == 200
    assert client.get(f"{API}/crop-scans/{mid}").status_code == 404
    assert client.post(f"{API}/crop-scans/{mid}/feedback", json={"isAccurate": True}).status_code == 404
    assert client.post(f"{API}/crop-scans/{mid}/feedback", json={"isAccurate": True}, headers=owner).status_code == 201


def test_scan_only_links_to_fields_the_user_owns(client, make_user, make_farm):
    owner, _ = make_user()
    stranger, _ = make_user()
    farm = make_farm(owner)
    files = {"image": ("leaf.jpg", _jpeg(), "image/jpeg")}

    # A stranger naming someone else's field must not attach a scan to it...
    r = client.post(f"{API}/crop-scans", files=files, data={"crop": "rice", "farm_id": farm["id"]}, headers=stranger)
    assert r.status_code == 200
    assert client.get(f"{API}/farms/{farm['id']}/crop-scans", headers=owner).json() == []

    # ...the owner can, and a sample-field id (not a database row) must not crash the insert.
    r = client.post(f"{API}/crop-scans", files=files, data={"crop": "rice", "farm_id": farm["id"]}, headers=owner)
    assert r.status_code == 200
    assert len(client.get(f"{API}/farms/{farm['id']}/crop-scans", headers=owner).json()) == 1
    r = client.post(f"{API}/crop-scans", files=files, data={"crop": "rice", "farm_id": "farm_sample_bogura"}, headers=owner)
    assert r.status_code == 200


def test_deleting_account_removes_stored_photos(client, make_user, upload_dir):
    headers, _ = make_user()
    before = set(upload_dir.iterdir())
    r = client.post(f"{API}/crop-scans", files={"image": ("leaf.jpg", _jpeg(), "image/jpeg")},
                    data={"crop": "rice"}, headers=headers)
    assert r.status_code == 200
    assert len(set(upload_dir.iterdir()) - before) == 1, "signed-in users' photos are kept"

    assert client.delete(f"{API}/auth/me", headers=headers).status_code == 204
    assert set(upload_dir.iterdir()) == before
    assert client.get(f"{API}/auth/me", headers=headers).status_code == 401


# --------------------------------------------------------------------------- uploads
def test_upload_validation(client, monkeypatch):
    post = lambda name, data, ctype: client.post(  # noqa: E731
        f"{API}/crop-scans", files={"image": (name, data, ctype)}, data={"crop": "rice"})

    assert post("empty.jpg", b"", "image/jpeg").status_code == 400
    assert post("notes.txt", b"hello", "text/plain").status_code == 415
    assert post("fake.jpg", b"definitely not a jpeg", "image/jpeg").status_code == 400

    gif = io.BytesIO()
    Image.new("P", (16, 16)).save(gif, format="GIF")
    assert post("sneaky.png", gif.getvalue(), "image/png").status_code == 415  # content must match

    monkeypatch.setattr(settings, "MAX_IMAGE_SIZE_BYTES", 2048)
    assert post("big.jpg", _noisy_jpeg(), "image/jpeg").status_code == 413


def test_invalid_crop_name_rejected(client):
    r = client.post(f"{API}/crop-scans", files={"image": ("l.jpg", _jpeg(), "image/jpeg")}, data={"crop": "../etc"})
    assert r.status_code == 422


def test_model_test_endpoint_validates_images(client):
    r = client.post(f"{API}/models/rice_mobilenetv3/test", files={"file": ("x.txt", b"nope", "text/plain")})
    assert r.status_code == 415


def test_admin_cannot_overwrite_core_models(client, admin_headers):
    files = {"model_file": ("evil.onnx", b"x" * 2048, "application/octet-stream")}
    r = client.post(f"{API}/models/upload", headers=admin_headers, files=files,
                    data={"model_id": "rice_mobilenetv3", "name": "Overwrite", "crop_type": "rice"})
    assert r.status_code == 400
    assert "core" in r.json()["detail"].lower()


def test_bad_model_upload_does_not_register_anything(client, admin_headers):
    files = {"model_file": ("junk.onnx", b"not an onnx model" * 200, "application/octet-stream")}
    r = client.post(f"{API}/models/upload", headers=admin_headers, files=files,
                    data={"model_id": "junk_model", "name": "Junk", "crop_type": "rice"})
    assert r.status_code == 400
    assert not (settings.MODELS_DIR / "junk_model.onnx").exists()
    assert not (settings.MODELS_DIR / "junk_model.onnx.uploading").exists()
    assert client.get(f"{API}/models/junk_model").status_code == 404


# ------------------------------------------------------------------- CORS, health, limits
def test_cors_does_not_reflect_arbitrary_origins(client):
    r = client.options(f"{API}/auth/me", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert r.headers.get("access-control-allow-origin") != "https://evil.example"
    assert r.headers.get("access-control-allow-origin") != "*"

    ok = client.options(f"{API}/auth/me", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-credentials" not in ok.headers


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"


def test_only_this_site_may_use_the_microphone_and_nothing_else_is_granted(client):
    policy = client.get("/health").headers["permissions-policy"]
    assert "microphone=(self)" in policy          # voice questions work for our own pages
    for feature in ("camera", "geolocation", "payment"):
        assert f"{feature}=()" in policy           # switched off for everyone, including embedded frames


def test_health_reports_real_state(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["database"] == "connected"
    assert body["models"]["count"] >= 2
    assert "rice_mobilenetv3" in body["models"]["loaded"]
    assert "production-ready" not in r.text


def test_uploaded_photos_are_not_served_publicly(client):
    assert client.get("/uploads/anything.jpg").status_code == 404


def test_failed_logins_are_throttled_per_account(client, make_user, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    login_failures.reset()
    _, user = make_user()
    for _ in range(login_failures.limit):
        r = client.post(f"{API}/auth/login", json={"email": user["email"], "password": "wrong-password"})
        assert r.status_code == 401
    r = client.post(f"{API}/auth/login", json={"email": user["email"], "password": "wrong-password"})
    assert r.status_code == 429
    assert "retry-after" in r.headers
    login_failures.reset()


def test_rate_limiter_window(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    limiter = RateLimiter(limit=2, window_seconds=60, name="things")
    limiter.check("k"); limiter.hit("k")
    limiter.check("k"); limiter.hit("k")
    with pytest.raises(Exception) as exc:
        limiter.check("k")
    assert getattr(exc.value, "status_code", None) == 429
    limiter.check("other-key")  # budgets are per key
    limiter.clear("k")
    limiter.check("k")


# --------------------------------------------------------------- districts & coordinates
def test_new_districts_resolve_to_the_right_place(client, make_user, make_farm):
    headers, _ = make_user()
    cumilla = make_farm(headers, name="Cumilla plot", district="cumilla")
    assert abs(cumilla["lat"] - 23.46) < 0.1 and abs(cumilla["lng"] - 91.18) < 0.1
    assert "কুমিল্লা" in cumilla["nameBn"]
    chattogram = make_farm(headers, name="Port plot", district="chattogram")
    assert abs(chattogram["lat"] - 22.36) < 0.1

    bad = client.post(f"{API}/farms", headers=headers, json={
        "name": "Nowhere", "crop": "rice", "districtId": "atlantis", "areaAcres": 1, "plantingDate": "2026-07-15"})
    assert bad.status_code == 422


def test_weather_for_unknown_fields_requires_coordinates(client):
    assert client.get(f"{API}/farms/farm_guest_local_1/weather").status_code == 404
    ok = client.get(f"{API}/farms/farm_guest_local_1/weather", params={"lat": 22.36, "lng": 91.78})
    assert ok.status_code == 200
    assert client.get(f"{API}/farms/farm_guest_local_1/weather", params={"lat": 51.5, "lng": -0.1}).status_code == 422


def test_weather_for_someone_elses_field_is_hidden(client, make_user, make_farm):
    owner, _ = make_user()
    stranger, _ = make_user()
    fid = make_farm(owner)["id"]
    assert client.get(f"{API}/farms/{fid}/overview", headers=owner).status_code == 200
    assert client.get(f"{API}/farms/{fid}/overview").status_code == 404
    assert client.get(f"{API}/farms/{fid}/overview", headers=stranger).status_code == 404
