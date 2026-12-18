"""A340 S1 — the REST API accepts Clerk SESSION tokens only.

Every JWT the Clerk instance signs (session, OAuth access token, OIDC ID token)
is RS256 with the SAME key. Before S1 the signature was the only check, so any
of them opened the whole REST API, ``DELETE /api/state`` included. Token shapes
measured on the dev instance on 2026-12-18 (docs/audit/A340_phase1_analysis.md).
End to end through ``get_user_id``, with a local key instead of Clerk's.
"""
from __future__ import annotations

import json
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from jwt import PyJWKClient

from backend.api import auth, deps

KEY = rsa.generate_private_key(65537, 2048)
OTHER_KEY = rsa.generate_private_key(65537, 2048)
ISS = "https://clerk.example.test"

SESSION = {"sid": "sess_1", "sts": "active", "v": 2, "fva": [0, -1]}
OAUTH = {"client_id": "c", "scope": "profile offline_access", "jti": "oat_1"}
ID_TOKEN = {"sid": "sess_1", "aud": ["c"], "at_hash": "h", "email": "a@example.com"}
SESSION_CAT = {"cat": "cl_B7d4PD111AAA"}
ID_CAT = {"cat": "cl_B7d4PD444AAA"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(auth, "CLERK_JWKS_URL", ISS + "/.well-known/jwks.json")
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key())) | {"kid": "k", "use": "sig"}
    monkeypatch.setattr(PyJWKClient, "fetch_data", lambda self: {"keys": [jwk]})
    auth._get_jwk_client.cache_clear()
    looked_up: list = []
    monkeypatch.setattr(auth, "lookup_or_create_user", lambda cid: looked_up.append(cid) or "uid-1")
    app = FastAPI()

    @app.delete("/api/state")
    def wipe(user_id=Depends(deps.get_user_id)):
        return {"user_id": user_id}

    c = TestClient(app)
    c.looked_up = looked_up
    yield c
    auth._get_jwk_client.cache_clear()


def _token(claims, *, key=KEY, **header):
    now = int(time.time())
    base = {"iss": ISS, "iat": now, "nbf": now - 10, "exp": now + 60, "sub": "user_1"}
    merged = {k: v for k, v in (base | claims).items() if v is not None}
    return jwt.encode(merged, key, "RS256", headers={"kid": "k", **header})


def _call(client, token):
    return client.delete("/api/state", headers={"Authorization": "Bearer " + token})


@pytest.mark.parametrize("claims", [
    pytest.param(SESSION | {"azp": "https://climbagent.app"}, id="browser"),
    pytest.param(SESSION, id="native-no-azp"),
    pytest.param(SESSION | {"sts": None}, id="v1-no-sts"),
    pytest.param(SESSION | {"brand_new_claim": 1}, id="unknown-claim-ignored"),
])
def test_session_tokens_pass(client, claims):
    r = _call(client, _token(claims, **SESSION_CAT))
    assert (r.status_code, r.json()) == (200, {"user_id": "uid-1"})


@pytest.mark.parametrize("claims,header", [
    pytest.param(OAUTH, {"typ": "at+jwt"}, id="oauth-access-token"),
    pytest.param(OAUTH | {"aud": "https://api.example.test/mcp"}, {"typ": "at+jwt"}, id="oauth-with-aud"),
    pytest.param(OAUTH | {"sid": "sess_1"}, SESSION_CAT, id="oauth-disguised-as-session"),
    pytest.param(ID_TOKEN, ID_CAT, id="oidc-id-token"),
    pytest.param(ID_TOKEN, SESSION_CAT, id="id-token-with-session-cat"),
    pytest.param(SESSION, {"cat": "cl_B7d4PD222AAA"}, id="jwt-template"),
    pytest.param(SESSION, {}, id="no-cat"),
    pytest.param(SESSION | {"sts": "pending"}, SESSION_CAT, id="pending-session"),
    pytest.param(SESSION | {"sid": None}, SESSION_CAT, id="no-sid"),
    pytest.param(SESSION | {"sub": "mch_1"}, SESSION_CAT, id="machine-subject"),
    pytest.param(SESSION | {"iss": "https://evil.example"}, SESSION_CAT, id="wrong-issuer"),
    pytest.param(SESSION | {"exp": 1}, SESSION_CAT, id="expired"),
    pytest.param(SESSION | {"exp": None}, SESSION_CAT, id="no-exp"),
])
def test_everything_else_is_401_and_looks_up_nobody(client, claims, header):
    r = _call(client, _token(claims, **header))
    assert r.status_code == 401
    assert client.looked_up == []


def test_wrong_key_is_401(client):
    assert _call(client, _token(SESSION, key=OTHER_KEY, **SESSION_CAT)).status_code == 401


def test_underivable_issuer_refuses_everybody(client, monkeypatch):
    """Fail closed: without an issuer no token is accepted."""
    monkeypatch.setattr(auth, "CLERK_JWKS_URL", ISS + "/jwks")
    assert _call(client, _token(SESSION, **SESSION_CAT)).status_code == 401
