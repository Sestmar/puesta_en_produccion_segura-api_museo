"""Google sign-in for the mobile app: Custom Tabs + one-time code + PKCE verifier."""

import secrets
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import sqlalchemy as sa
from alembic.config import Config
from sqlalchemy import select

from alembic import command
from app import oauth
from app.config import settings
from app.cookies import OAUTH_STATE_COOKIE_NAME
from app.models import AuditLog, MobileOAuthCode, User
from tests.conftest import refresh_cookie

GOOGLE_CALLBACK = "/auth/google/callback"
EXCHANGE = "/auth/google/mobile/exchange"
APP_REDIRECT = "es.museo.app://oauth"


@pytest.fixture()
def google_settings(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "client-id.apps.googleusercontent.com")
    monkeypatch.setattr(settings, "google_client_secret", "client-secret")
    monkeypatch.setattr(settings, "google_redirect_uri", "http://testserver/auth/google/callback")
    monkeypatch.setattr(settings, "frontend_url", "http://frontend.test")
    monkeypatch.setattr(settings, "mobile_oauth_redirect_uri", APP_REDIRECT)
    return settings


@pytest.fixture()
def fake_google(monkeypatch):
    monkeypatch.setattr("app.routers.oauth.exchange_code", lambda code: "access-token")
    monkeypatch.setattr(
        "app.routers.oauth.fetch_userinfo",
        lambda token: {"sub": "google-sub-m", "email": "grace@example.com"},
    )


def new_verifier() -> str:
    return secrets.token_urlsafe(48)


def mobile_callback(client, *, challenge, browser_state=True, **params):
    state = oauth.create_mobile_state(challenge)
    cookies = {OAUTH_STATE_COOKIE_NAME: state} if browser_state else {}
    query = {"code": "auth-code", "state": state, **params}
    return client.get(GOOGLE_CALLBACK, params=query, cookies=cookies, follow_redirects=False)


def app_redirect_params(response) -> dict[str, list[str]]:
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith(f"{APP_REDIRECT}?")
    return parse_qs(urlparse(location).query)


def code_for_app(client, verifier: str) -> str:
    response = mobile_callback(client, challenge=oauth.challenge_for(verifier))
    return app_redirect_params(response)["code"][0]


# --------------------------------------------------------------------------- login


def test_mobile_login_embeds_challenge_in_signed_state(client, google_settings):
    challenge = oauth.challenge_for(new_verifier())
    r = client.get(
        "/auth/google/login",
        params={"client": "mobile", "challenge": challenge},
        follow_redirects=False,
    )
    assert r.status_code == 307
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    assert oauth.mobile_challenge_from_state(state) == challenge
    # A mobile state is never a valid web state.
    assert oauth.verify_state(state) is False
    assert r.cookies.get(OAUTH_STATE_COOKIE_NAME) == state


def test_mobile_login_requires_challenge(client, google_settings):
    r = client.get("/auth/google/login", params={"client": "mobile"}, follow_redirects=False)
    assert r.status_code == 422


@pytest.mark.parametrize(
    "params",
    [
        {"client": "mobile", "challenge": "too-short"},
        {"client": "mobile", "challenge": "!" * 43},
        {"client": "desktop", "challenge": "a" * 43},
    ],
)
def test_mobile_login_rejects_malformed_parameters(client, google_settings, params):
    r = client.get("/auth/google/login", params=params, follow_redirects=False)
    assert r.status_code == 422


# ------------------------------------------------------------------------ callback


def test_mobile_callback_returns_one_time_code_without_cookie(
    client, google_settings, fake_google, db
):
    verifier = new_verifier()
    r = mobile_callback(client, challenge=oauth.challenge_for(verifier))

    params = app_redirect_params(r)
    assert set(params) == {"code"}
    # The session is opened on redemption, never in the browser.
    assert r.cookies.get(settings.refresh_cookie_name) is None
    row = db.scalar(select(MobileOAuthCode))
    assert row is not None
    assert row.code_hash != params["code"][0]  # only the hash is stored
    actions = db.scalars(select(AuditLog.action)).all()
    assert "auth.oauth.signup" in actions


def test_mobile_callback_requires_browser_state_cookie(client, google_settings, fake_google):
    r = mobile_callback(client, challenge=oauth.challenge_for(new_verifier()), browser_state=False)
    assert r.status_code == 400


def test_mobile_callback_rejects_tampered_challenge(client, google_settings, fake_google):
    state = oauth.create_mobile_state(oauth.challenge_for(new_verifier()))
    nonce, issued_at, _challenge, signature = state.split(".")
    forged = f"{nonce}.{issued_at}.{oauth.challenge_for(new_verifier())}.{signature}"
    r = client.get(
        GOOGLE_CALLBACK,
        params={"code": "auth-code", "state": forged},
        cookies={OAUTH_STATE_COOKIE_NAME: forged},
        follow_redirects=False,
    )
    assert r.status_code == 400


def test_mobile_callback_google_error_goes_back_to_app(client, google_settings):
    state = oauth.create_mobile_state(oauth.challenge_for(new_verifier()))
    r = client.get(
        GOOGLE_CALLBACK,
        params={"state": state, "error": "access_denied"},
        cookies={OAUTH_STATE_COOKIE_NAME: state},
        follow_redirects=False,
    )
    assert app_redirect_params(r) == {"error": ["oauth"]}


def test_mobile_callback_oauth_failure_goes_back_to_app(client, google_settings, monkeypatch):
    def reject(code):
        raise oauth.OAuthError("token exchange rejected")

    monkeypatch.setattr("app.routers.oauth.exchange_code", reject)
    r = mobile_callback(client, challenge=oauth.challenge_for(new_verifier()))
    assert app_redirect_params(r) == {"error": ["oauth"]}


def test_mobile_callback_inactive_user_gets_no_code(client, google_settings, fake_google, db):
    code_for_app(client, new_verifier())  # creates the account
    user = db.scalar(select(User).where(User.oauth_subject == "google-sub-m"))
    user.is_active = False
    db.commit()

    r = mobile_callback(client, challenge=oauth.challenge_for(new_verifier()))
    assert app_redirect_params(r) == {"error": ["oauth"]}


def test_web_callback_is_unchanged(client, google_settings, fake_google):
    state = oauth.create_state()
    r = client.get(
        GOOGLE_CALLBACK,
        params={"code": "auth-code", "state": state},
        cookies={OAUTH_STATE_COOKIE_NAME: state},
        follow_redirects=False,
    )
    assert r.status_code == 303
    assert r.headers["location"] == "http://frontend.test/login?oauth=success"
    assert refresh_cookie(r)


# ------------------------------------------------------------------------ exchange


def test_exchange_opens_session_with_refresh_cookie(client, google_settings, fake_google):
    verifier = new_verifier()
    code = code_for_app(client, verifier)

    r = client.post(EXCHANGE, json={"code": code, "verifier": verifier})
    assert r.status_code == 200
    token = r.json()["access_token"]
    cookie = refresh_cookie(r)
    assert cookie

    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["role"] == "admin"  # first account of the installation
    # The refresh cookie behaves exactly like a password login.
    refreshed = client.post("/auth/refresh", cookies={"refresh_token": cookie})
    assert refreshed.status_code == 200


def test_exchange_code_is_single_use(client, google_settings, fake_google):
    verifier = new_verifier()
    code = code_for_app(client, verifier)
    assert client.post(EXCHANGE, json={"code": code, "verifier": verifier}).status_code == 200

    replay = client.post(EXCHANGE, json={"code": code, "verifier": verifier})
    assert replay.status_code == 400
    assert replay.json()["detail"] == "Invalid or expired code"


def test_exchange_wrong_verifier_burns_the_code(client, google_settings, fake_google):
    verifier = new_verifier()
    code = code_for_app(client, verifier)

    # An app that intercepted the redirect does not have the verifier.
    stolen = client.post(EXCHANGE, json={"code": code, "verifier": new_verifier()})
    assert stolen.status_code == 400
    # And its failed attempt leaves nothing for a second try.
    legit = client.post(EXCHANGE, json={"code": code, "verifier": verifier})
    assert legit.status_code == 400


def test_exchange_expired_code(client, google_settings, fake_google, db):
    verifier = new_verifier()
    code = code_for_app(client, verifier)
    row = db.scalar(select(MobileOAuthCode))
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    r = client.post(EXCHANGE, json={"code": code, "verifier": verifier})
    assert r.status_code == 400


def test_exchange_unknown_code(client, google_settings):
    r = client.post(EXCHANGE, json={"code": "x" * 43, "verifier": new_verifier()})
    assert r.status_code == 400


def test_exchange_rejects_user_disabled_after_callback(client, google_settings, fake_google, db):
    verifier = new_verifier()
    code = code_for_app(client, verifier)
    user = db.scalar(select(User).where(User.oauth_subject == "google-sub-m"))
    user.is_active = False
    db.commit()

    r = client.post(EXCHANGE, json={"code": code, "verifier": verifier})
    assert r.status_code == 400
    assert refresh_cookie(r) is None


@pytest.mark.parametrize(
    "body",
    [
        {"code": "x" * 43},
        {"code": "x" * 43, "verifier": "short"},
        {"code": "x" * 43, "verifier": "ñ" * 43},
        {"code": "x" * 43, "verifier": "a" * 43, "user_id": 1},
    ],
)
def test_exchange_validates_body(client, google_settings, body):
    assert client.post(EXCHANGE, json=body).status_code == 422


def test_exchange_unavailable_when_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", None)
    monkeypatch.setattr(settings, "google_client_secret", None)
    r = client.post(EXCHANGE, json={"code": "x" * 43, "verifier": new_verifier()})
    assert r.status_code == 503


# ------------------------------------------------------------------------- helpers


def test_mobile_state_expires(monkeypatch):
    state = oauth.create_mobile_state(oauth.challenge_for(new_verifier()))
    later = time.time() + oauth.STATE_MAX_AGE_SECONDS + 1
    monkeypatch.setattr(oauth.time, "time", lambda: later)
    assert oauth.mobile_challenge_from_state(state) is None


def test_mobile_state_rejects_malformed_values(monkeypatch):
    assert oauth.mobile_challenge_from_state(oauth.create_state()) is None
    # Correctly signed, but the timestamp is not a number.
    payload = f"nonce.not-a-time.{oauth.challenge_for(new_verifier())}"
    assert oauth.mobile_challenge_from_state(f"{payload}.{oauth._sign(payload)}") is None
    # Correctly signed, but the challenge is not a S256 challenge.
    payload = f"nonce.{int(time.time())}.not-a-challenge"
    assert oauth.mobile_challenge_from_state(f"{payload}.{oauth._sign(payload)}") is None


def test_challenge_matches_rfc7636_example():
    # Appendix B of RFC 7636.
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    assert oauth.challenge_for(verifier) == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


def test_issuing_a_code_prunes_expired_ones(client, google_settings, fake_google, db):
    code_for_app(client, new_verifier())
    stale = db.scalar(select(MobileOAuthCode))
    stale.expires_at = datetime.now(UTC) - timedelta(minutes=5)
    db.commit()
    stale_hash = stale.code_hash

    code_for_app(client, new_verifier())
    db.expire_all()
    hashes = db.scalars(select(MobileOAuthCode.code_hash)).all()
    assert stale_hash not in hashes
    assert len(hashes) == 1


def test_mobile_oauth_codes_migration_upgrades_and_downgrades(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'migration.db').as_posix()}"
    monkeypatch.setattr(settings, "database_url", url)
    cfg = Config()
    cfg.set_main_option("script_location", "alembic")
    engine = sa.create_engine(url)

    command.upgrade(cfg, "head")
    assert "mobile_oauth_codes" in sa.inspect(engine).get_table_names()
    command.downgrade(cfg, "b7f3c1d9e2a4")
    assert "mobile_oauth_codes" not in sa.inspect(engine).get_table_names()
    command.upgrade(cfg, "head")
    assert "mobile_oauth_codes" in sa.inspect(engine).get_table_names()
    engine.dispose()
