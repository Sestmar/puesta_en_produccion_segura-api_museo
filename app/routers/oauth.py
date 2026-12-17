"""Google sign-in (OAuth 2.0 authorization code flow).

``GET /auth/google/login`` redirects the browser to Google's consent screen;
``GET /auth/google/callback`` receives the authorization code, resolves the
Google identity and opens a normal server-side session. The refresh token is
delivered in the same httpOnly cookie as ``/auth/login``, so the SPA only has to
call ``/auth/refresh`` after being redirected back.
"""

from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.audit import AuditAction, record_event
from app.config import settings
from app.cookies import (
    OAUTH_STATE_COOKIE_NAME,
    clear_oauth_state_cookie,
    set_oauth_state_cookie,
    set_refresh_cookie,
)
from app.database import get_db
from app.oauth import (
    PKCE_CHALLENGE_PATTERN,
    STATE_MAX_AGE_SECONDS,
    OAuthError,
    build_authorization_url,
    create_mobile_state,
    create_state,
    exchange_code,
    fetch_userinfo,
    find_or_create_user,
    google_configured,
    issue_mobile_code,
    mobile_challenge_from_state,
    redeem_mobile_code,
    state_matches,
    verify_state,
)
from app.ratelimit import limiter
from app.schemas import MobileOAuthExchange, TokenOut
from app.security import create_access_token
from app.sessions import create_session

router = APIRouter(prefix="/auth/google", tags=["authentication"])


def _not_configured() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Google sign-in is not configured",
    )


def _frontend_redirect(outcome: str) -> RedirectResponse:
    base = settings.frontend_url.rstrip("/")
    response = RedirectResponse(
        f"{base}/login?oauth={outcome}", status_code=status.HTTP_303_SEE_OTHER
    )
    clear_oauth_state_cookie(response)
    return response


def _mobile_redirect(**params: str) -> RedirectResponse:
    """Hand the result back to the app through its fixed redirect URI."""
    target = f"{settings.mobile_oauth_redirect_uri}?{urlencode(params)}"
    response = RedirectResponse(target, status_code=status.HTTP_303_SEE_OTHER)
    clear_oauth_state_cookie(response)
    return response


@router.get("/status")
def google_status() -> dict[str, bool]:
    """Tell the SPA whether to offer the Google button."""
    return {"enabled": google_configured()}


@router.get("/login")
@limiter.limit(lambda: settings.oauth_rate_limit)
def google_login(
    request: Request,
    client: Literal["mobile"] | None = None,
    challenge: Annotated[str | None, Query(pattern=PKCE_CHALLENGE_PATTERN)] = None,
):
    if not google_configured():
        raise _not_configured()
    if client == "mobile":
        # The app must commit to a PKCE challenge before the flow starts.
        if challenge is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="PKCE challenge required for the mobile client",
            )
        state = create_mobile_state(challenge)
    else:
        state = create_state()
    response = RedirectResponse(build_authorization_url(state))
    set_oauth_state_cookie(response, state, STATE_MAX_AGE_SECONDS)
    return response


@router.get("/callback")
@limiter.limit(lambda: settings.oauth_rate_limit)
def google_callback(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
):
    if not google_configured():
        raise _not_configured()
    mobile_challenge = mobile_challenge_from_state(state) if state else None
    if error is not None or not code or not state:
        if mobile_challenge is not None:
            return _mobile_redirect(error="oauth")
        return _frontend_redirect("error")
    # A valid signature only proves the server issued the state; the cookie proves
    # this browser started the flow, which stops login CSRF with an attacker's code.
    if not (verify_state(state) or mobile_challenge is not None) or not state_matches(
        state, request.cookies.get(OAUTH_STATE_COOKIE_NAME)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state",
        )
    try:
        access_token = exchange_code(code)
        identity = fetch_userinfo(access_token)
        user, created = find_or_create_user(
            db, subject=identity["sub"], email=identity["email"]
        )
    except OAuthError:
        if mobile_challenge is not None:
            return _mobile_redirect(error="oauth")
        return _frontend_redirect("error")

    if not user.is_active:
        record_event(
            db,
            action=AuditAction.LOGIN_BLOCKED,
            actor=user.username,
            details={"username": user.username, "provider": "google"},
            request=request,
        )
        if mobile_challenge is not None:
            return _mobile_redirect(error="oauth")
        return _frontend_redirect("error")

    record_event(
        db,
        action=AuditAction.OAUTH_SIGNUP if created else AuditAction.OAUTH_LOGIN,
        actor=user.username,
        resource_type="user",
        resource_id=user.id,
        details={"username": user.username, "role": user.role, "provider": "google"},
        request=request,
    )
    if mobile_challenge is not None:
        # No cookie here: Custom Tabs and the app do not share cookies. The app
        # redeems the code with its verifier and gets the session there.
        code_for_app = issue_mobile_code(db, user=user, challenge=mobile_challenge)
        return _mobile_redirect(code=code_for_app)
    refresh_token, _session = create_session(db, user=user, request=request)
    response = _frontend_redirect("success")
    set_refresh_cookie(response, refresh_token)
    return response


@router.post("/mobile/exchange", response_model=TokenOut)
@limiter.limit(lambda: settings.oauth_rate_limit)
def google_mobile_exchange(
    request: Request,
    response: Response,
    body: MobileOAuthExchange,
    db: Annotated[Session, Depends(get_db)],
):
    """Redeem the one-time code from the mobile callback for a normal session."""
    if not google_configured():
        raise _not_configured()
    user = redeem_mobile_code(db, code=body.code, verifier=body.verifier)
    # The account may have been disabled in the seconds since the callback.
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired code",
        )
    refresh_token, session = create_session(db, user=user, request=request)
    access_token = create_access_token(
        subject=user.username, role=user.role, session_id=session.id
    )
    set_refresh_cookie(response, refresh_token)
    return {"access_token": access_token, "token_type": "bearer"}
