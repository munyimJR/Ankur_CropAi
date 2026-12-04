"""Single-container mode: the API process also serves the built web app."""
import logging

import pytest
from fastapi.testclient import TestClient

from app.frontend import CONTENT_SECURITY_POLICY
from app.main import create_app
from app.services.inference_service import ModelSession, looks_like_lfs_pointer

INDEX = b'<!doctype html><html><body><div id="root"></div><script type="module" src="/assets/index-abc123.js"></script></body></html>'


@pytest.fixture
def dist(tmp_path):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "photos").mkdir()
    (d / "index.html").write_bytes(INDEX)
    (d / "assets" / "index-abc123.js").write_text("console.log('ankur')")
    (d / "assets" / "style-def456.css").write_text("body{margin:0}")
    (d / "assets" / "font-1.woff2").write_bytes(b"wOF2-fake")
    (d / "photos" / "leaf.webp").write_bytes(b"RIFFxxxxWEBP")
    (tmp_path / "secret.txt").write_text("TOP SECRET OUTSIDE DIST")
    return d


@pytest.fixture
def web(dist):
    with TestClient(create_app(dist)) as c:
        yield c


def test_root_and_client_side_routes_return_the_app_shell(web):
    for path in ("/", "/app", "/app/check", "/app/fields/anything/deep"):
        r = web.get(path)
        assert r.status_code == 200, path
        assert r.content == INDEX
        assert r.headers["content-type"].startswith("text/html")
        assert r.headers["cache-control"] == "no-cache"


def test_shell_carries_a_strict_content_security_policy(web):
    csp = web.get("/").headers["content-security-policy"]
    assert csp == CONTENT_SECURITY_POLICY
    assert "script-src 'self'" in csp and "'unsafe-inline'" not in csp.split("style-src")[0]
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp  # inline styles only, never inline scripts


def test_static_files_get_correct_types_and_caching(web):
    js = web.get("/assets/index-abc123.js")
    assert js.status_code == 200 and js.headers["content-type"].startswith("text/javascript")
    assert js.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert web.get("/assets/style-def456.css").headers["content-type"].startswith("text/css")
    assert web.get("/assets/font-1.woff2").headers["content-type"] == "font/woff2"
    photo = web.get("/photos/leaf.webp")
    assert photo.headers["content-type"] == "image/webp"
    assert photo.headers["cache-control"] == "public, max-age=86400"


def test_a_missing_asset_is_a_404_not_html_pretending_to_be_javascript(web):
    for path in ("/assets/index-OLD999.js", "/photos/nope.webp", "/favicon.ico"):
        r = web.get(path)
        assert r.status_code == 404, path
        assert b'id="root"' not in r.content


def test_api_routes_win_and_unknown_api_paths_stay_json_404s(web):
    assert web.get("/api/v1/health").json()["service"] == "Ankur API"
    assert web.get("/health").status_code == 200
    assert web.get("/api/docs").status_code == 200
    missing = web.get("/api/v1/definitely-not-a-route")
    assert missing.status_code == 404 and missing.headers["content-type"].startswith("application/json")
    assert b'id="root"' not in missing.content
    assert web.get("/api/nope").status_code == 404
    assert web.get("/uploads/anything.jpg").status_code == 404  # photos are never served


def test_path_traversal_cannot_escape_the_dist_folder(web):
    attempts = [
        "/../secret.txt", "/..%2fsecret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt",
        "/assets/..%2f..%2fsecret.txt", "/..\\secret.txt", "/%2e%2e%5csecret.txt",
    ]
    for path in attempts:
        r = web.get(path)
        assert b"TOP SECRET" not in r.content, path


def test_head_requests_and_post_to_the_shell(web):
    assert web.head("/app").status_code == 200
    assert web.post("/app/check").status_code == 405


def test_responses_are_compressed_when_the_client_accepts_it(web, dist):
    big = "x" * 50_000
    (dist / "assets" / "big-000.js").write_text(big)
    r = web.get("/assets/big-000.js", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"
    assert r.text == big  # transparently decoded by the client


def test_app_without_a_dist_folder_serves_only_the_api(tmp_path):
    with TestClient(create_app(None)) as c:
        assert c.get("/").status_code == 404
        assert c.get("/api/v1/health").status_code == 200
    with TestClient(create_app(tmp_path / "does-not-exist")) as c:  # misconfigured path: API still works
        assert c.get("/").status_code == 404
        assert c.get("/health").status_code == 200


def test_api_calls_work_normally_through_the_combined_app(web):
    r = web.get("/api/v1/crop-scans/coverage")
    assert r.status_code == 200 and {c["crop"] for c in r.json()} >= {"rice", "potato"}
    assert web.get("/api/v1/farms").status_code == 200


# ---------------------------------------------------------------- Git LFS pointer detection
LFS_POINTER = (
    b"version https://git-lfs.github.com/spec/v1\n"
    b"oid sha256:4d7a214614ab2935c943f9e0ff69d22eadbb8f32b1258daaa5e2ca24d17e2393\nsize 17088395\n"
)


def test_lfs_pointer_files_are_recognised(tmp_path):
    pointer = tmp_path / "model.onnx"
    pointer.write_bytes(LFS_POINTER)
    assert looks_like_lfs_pointer(pointer) is True
    real = tmp_path / "real.onnx"
    real.write_bytes(b"\x08\x07" + b"\x00" * 5000)
    assert looks_like_lfs_pointer(real) is False
    assert looks_like_lfs_pointer(tmp_path / "missing.onnx") is False


def test_a_pointer_instead_of_weights_gives_a_clear_error_not_a_crash(tmp_path, caplog):
    pointer = tmp_path / "rice.onnx"
    pointer.write_bytes(LFS_POINTER)
    caplog.set_level(logging.ERROR)
    session = ModelSession("rice_stub", pointer)
    assert session.is_ready() is False
    assert "git lfs pull" in caplog.text.lower()
