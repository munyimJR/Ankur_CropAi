"""Settings that decide whether a hosted deployment works: database URL schemes and client IPs
behind a proxy (which rate limits depend on)."""
import pytest
from starlette.requests import Request

from app.config import Settings, settings
from app.ratelimit import client_ip

from conftest import API


# --------------------------------------------------------------------------- database URLs
@pytest.mark.parametrize("given,expected", [
    ("postgres://u:p@host:5432/db", "postgresql+psycopg://u:p@host:5432/db"),
    ("postgresql://u:p@host/db?sslmode=require", "postgresql+psycopg://u:p@host/db?sslmode=require"),
    ("  postgresql://u:p@host/db  ", "postgresql+psycopg://u:p@host/db"),
    ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),  # already explicit: untouched
    ("sqlite:////app/data/ankur.db", "sqlite:////app/data/ankur.db"),
    ("sqlite://", "sqlite://"),
])
def test_database_urls_from_hosting_providers_use_the_installed_driver(given, expected):
    assert Settings(DATABASE_URL=given).DATABASE_URL == expected


def test_the_normalised_url_is_one_sqlalchemy_can_resolve_to_the_installed_driver():
    from sqlalchemy.engine import make_url
    url = make_url(Settings(DATABASE_URL="postgres://u:p@host/db").DATABASE_URL)
    assert url.drivername == "postgresql+psycopg"
    import psycopg  # noqa: F401  (psycopg 3 is a declared dependency; psycopg2 is not)


# ------------------------------------------------------------------------------ client IP
def request_with(forwarded=None, peer="10.0.0.9"):
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded is not None else []
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": (peer, 1234)})


@pytest.fixture
def behind_proxy(monkeypatch):
    monkeypatch.setattr(settings, "TRUST_PROXY_HEADERS", True)
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 1)


def test_forwarded_headers_are_ignored_unless_proxies_are_trusted():
    assert client_ip(request_with("1.2.3.4, 5.6.7.8")) == "10.0.0.9"


def test_one_trusted_proxy_the_last_entry_is_the_real_client(behind_proxy):
    assert client_ip(request_with("203.0.113.9")) == "203.0.113.9"
    # A client may send its own X-Forwarded-For; the proxy appends the true address after it.
    assert client_ip(request_with("6.6.6.6, 7.7.7.7, 203.0.113.9")) == "203.0.113.9"


def test_two_trusted_proxies_count_two_from_the_end(behind_proxy, monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 2)
    assert client_ip(request_with("6.6.6.6, 198.51.100.7, 10.1.1.1")) == "198.51.100.7"


def test_short_or_missing_headers_fall_back_safely(behind_proxy, monkeypatch):
    assert client_ip(request_with(None)) == "10.0.0.9"
    assert client_ip(request_with("")) == "10.0.0.9"
    monkeypatch.setattr(settings, "TRUSTED_PROXY_HOPS", 3)
    assert client_ip(request_with("203.0.113.9")) == "203.0.113.9"  # fewer hops than configured


def test_forging_the_front_of_the_header_does_not_dodge_rate_limits(client, behind_proxy, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    statuses = []
    for i in range(22):
        r = client.post(f"{API}/advisor/ask", json={"query": "water"},
                        headers={"X-Forwarded-For": f"10.99.0.{i}, 203.0.113.50"})
        statuses.append(r.status_code)
    assert statuses[:20] == [200] * 20
    assert statuses[20:] == [429, 429]  # one real client, however many fake addresses it invents


def test_different_real_clients_have_separate_budgets(client, behind_proxy, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    for _ in range(20):
        assert client.post(f"{API}/advisor/ask", json={"query": "water"},
                           headers={"X-Forwarded-For": "203.0.113.60"}).status_code == 200
    assert client.post(f"{API}/advisor/ask", json={"query": "water"},
                       headers={"X-Forwarded-For": "203.0.113.60"}).status_code == 429
    assert client.post(f"{API}/advisor/ask", json={"query": "water"},
                       headers={"X-Forwarded-For": "203.0.113.61"}).status_code == 200


# --------------------------------------------------------------- the Render blueprint vs the code
def test_render_blueprint_matches_the_code(client):
    """render.yaml cannot be validated without Render, but it can at least not contradict the app."""
    import pathlib
    import yaml

    root = pathlib.Path(__file__).resolve().parents[2]
    service = yaml.safe_load((root / "render.yaml").read_text(encoding="utf-8"))["services"][0]

    dockerfile = root / service["dockerfilePath"]
    assert dockerfile.is_file()
    text = dockerfile.read_text(encoding="utf-8")
    assert "${PORT}" in text.split("CMD", 1)[1], "the start command must honour the PORT the host assigns"

    for env in service["envVars"]:
        assert env["key"] in Settings.model_fields, f"{env['key']} is not a setting the app reads"
    keys = {e["key"] for e in service["envVars"]}
    assert {"SECRET_KEY", "ENVIRONMENT"} <= keys          # production refuses to start without these
    assert "PORT" not in keys and "DATABASE_URL" not in keys  # host-assigned / would override the image default

    assert client.get(service["healthCheckPath"]).status_code == 200
