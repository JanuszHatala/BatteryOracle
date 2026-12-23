import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

import api_server
import auth
import db

TEST_TEAM_DOMAIN = "myteam.cloudflareaccess.com"
TEST_ISSUER = f"https://{TEST_TEAM_DOMAIN}"
TEST_AUD = "test-audience-tag-123"
TEST_ADMIN_EMAIL = "admin@example.com"
TEST_USER_EMAIL = "user@example.com"


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    test_db_path = str(tmp_path / "test_auth.db")
    monkeypatch.setattr(db, "DB_PATH", test_db_path)
    db.init_db()


@pytest.fixture(scope="module")
def rsa_keys():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other_priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key(), other_priv


@pytest.fixture()
def mock_jwks(monkeypatch, rsa_keys):
    _, pub, _ = rsa_keys

    class FakeJWKClient:
        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=pub)

    monkeypatch.setattr(auth, "_get_jwk_client", lambda domain: FakeJWKClient())


def _mint_token(priv_key, email=TEST_ADMIN_EMAIL, aud=TEST_AUD, iss=TEST_ISSUER, exp_offset=3600):
    now = int(time.time())
    payload = {
        "email": email,
        "aud": [aud],
        "iss": iss,
        "iat": now,
        "nbf": now - 10,
        "exp": now + exp_offset,
    }
    return jwt.encode(payload, priv_key, algorithm="RS256", headers={"kid": "test-kid-1"})


def _enable_cf(monkeypatch, **overrides):
    env = {
        "CF_ACCESS_ENABLED": "true",
        "CF_ACCESS_TEAM_DOMAIN": TEST_TEAM_DOMAIN,
        "CF_ACCESS_AUD": TEST_AUD,
        "CF_ACCESS_ADMIN_EMAILS": TEST_ADMIN_EMAIL,
        "CF_ACCESS_ALLOWED_EMAILS": "",
        "CF_ACCESS_BYPASS_LAN": "false",
        "CF_ACCESS_BYPASS_CIDRS": "",
        "CF_ACCESS_PUBLIC_HOSTS": "battery.example.com",
    }
    env.update(overrides)
    for k, v in env.items():
        monkeypatch.setenv(k, v)


def test_auth_disabled_backward_compatible(monkeypatch):
    monkeypatch.setenv("CF_ACCESS_ENABLED", "false")
    client = TestClient(api_server.app)

    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 200
    data = resp.json()
    assert data["enabled"] is False
    assert data["authenticated"] is True
    assert data["role"] == "admin"
    assert data["auth_source"] == "disabled"
    assert data["logout_url"] is None

    assert client.get("/api/v1/reports").status_code == 200
    assert client.get("/api/v1/health").status_code == 200


def test_cf_enabled_missing_token_returns_401_health_stays_open(monkeypatch, mock_jwks):
    _enable_cf(monkeypatch)
    client = TestClient(api_server.app, client=("203.0.113.10", 50000))

    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/reports").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401


def test_cf_valid_jwt_in_header(monkeypatch, mock_jwks, rsa_keys):
    _enable_cf(monkeypatch)
    priv, _, _ = rsa_keys
    token = _mint_token(priv, email=TEST_ADMIN_EMAIL)
    client = TestClient(api_server.app, client=("203.0.113.10", 50000))

    resp = client.get("/api/v1/auth/me", headers={"Cf-Access-Jwt-Assertion": token})
    assert resp.status_code == 200
    data = resp.json()
    assert data["enabled"] is True
    assert data["authenticated"] is True
    assert data["email"] == TEST_ADMIN_EMAIL
    assert data["role"] == "admin"
    assert data["auth_source"] == "cloudflare_jwt"
    assert data["logout_url"] == "/cdn-cgi/access/logout"


def test_cf_valid_jwt_in_cookie(monkeypatch, mock_jwks, rsa_keys):
    _enable_cf(monkeypatch)
    priv, _, _ = rsa_keys
    token = _mint_token(priv, email=TEST_ADMIN_EMAIL)
    client = TestClient(api_server.app, client=("203.0.113.10", 50000))
    client.cookies.set("CF_Authorization", token)

    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 200
    assert resp.json()["email"] == TEST_ADMIN_EMAIL
    assert resp.json()["auth_source"] == "cloudflare_jwt"


@pytest.mark.parametrize(
    "case",
    ["wrong_sig", "wrong_aud", "wrong_iss", "expired"],
)
def test_cf_invalid_tokens_return_401(monkeypatch, mock_jwks, rsa_keys, case):
    _enable_cf(monkeypatch)
    priv, _, other_priv = rsa_keys
    if case == "wrong_sig":
        token = _mint_token(other_priv)
    elif case == "wrong_aud":
        token = _mint_token(priv, aud="wrong-audience")
    elif case == "wrong_iss":
        token = _mint_token(priv, iss="https://evil.cloudflareaccess.com")
    else:
        token = _mint_token(priv, exp_offset=-60)

    client = TestClient(api_server.app, client=("203.0.113.10", 50000))
    resp = client.get("/api/v1/reports", headers={"Cf-Access-Jwt-Assertion": token})
    assert resp.status_code == 401


def test_cf_allowlist_denies_unlisted_email(monkeypatch, mock_jwks, rsa_keys):
    _enable_cf(monkeypatch, CF_ACCESS_ALLOWED_EMAILS=TEST_ADMIN_EMAIL)
    priv, _, _ = rsa_keys
    token = _mint_token(priv, email="stranger@example.com")
    client = TestClient(api_server.app, client=("203.0.113.10", 50000))

    resp = client.get("/api/v1/reports", headers={"Cf-Access-Jwt-Assertion": token})
    assert resp.status_code == 403


def test_cf_rbac_non_admin_user_blocked_from_admin_endpoints(monkeypatch, mock_jwks, rsa_keys):
    _enable_cf(monkeypatch, CF_ACCESS_ALLOWED_EMAILS=f"{TEST_ADMIN_EMAIL},{TEST_USER_EMAIL}")
    priv, _, _ = rsa_keys
    user_token = _mint_token(priv, email=TEST_USER_EMAIL)
    headers = {"Cf-Access-Jwt-Assertion": user_token}
    client = TestClient(api_server.app, client=("203.0.113.10", 50000))

    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "user"

    assert client.get("/api/v1/reports", headers=headers).status_code == 200
    assert client.get("/api/v1/settings", headers=headers).status_code == 403
    assert client.post("/api/v1/settings", json={"night_start_hour": 22}, headers=headers).status_code == 403
    assert client.get("/api/v1/adb/status", headers=headers).status_code == 403


def test_lan_bypass_fail_closed(monkeypatch, mock_jwks):
    _enable_cf(
        monkeypatch,
        CF_ACCESS_BYPASS_LAN="true",
        CF_ACCESS_BYPASS_CIDRS="192.168.1.0/24",
        CF_ACCESS_PUBLIC_HOSTS="battery.example.com",
    )

    # Direct LAN request without CF headers or public Host -> allowed as admin
    lan_client = TestClient(api_server.app, client=("192.168.1.50", 50000))
    ok = lan_client.get("/api/v1/auth/me", headers={"Host": "192.168.1.10:8088"})
    assert ok.status_code == 200
    assert ok.json()["auth_source"] == "lan_bypass"
    assert ok.json()["role"] == "admin"

    # Same LAN IP with Cf-Ray header (e.g. cloudflared on same NAS) -> blocked
    assert lan_client.get("/api/v1/reports", headers={"Host": "192.168.1.10:8088", "Cf-Ray": "abc123"}).status_code == 401

    # Same LAN IP with Cf-Connecting-IP header -> blocked
    assert lan_client.get("/api/v1/reports", headers={"Host": "192.168.1.10:8088", "Cf-Connecting-IP": "1.2.3.4"}).status_code == 401

    # Same LAN IP with public Host -> blocked
    assert lan_client.get("/api/v1/reports", headers={"Host": "battery.example.com"}).status_code == 401

    # Untrusted external IP without CF headers -> blocked
    ext_client = TestClient(api_server.app, client=("203.0.113.99", 50000))
    assert ext_client.get("/api/v1/reports", headers={"Host": "192.168.1.10:8088"}).status_code == 401
