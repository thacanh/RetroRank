from fastapi import APIRouter, Depends, Request, Response

from app.auth.dependencies import (
    CsrfHeader,
    CsrfUser,
    CurrentUser,
    client_ip,
    guest_json,
    origin_guard,
)
from app.auth.service import authenticate, login, logout, register, verify_csrf
from app.config import settings
from app.errors import ApiError
from app.schemas import Credentials, LoginResult, RegisteredUser, Registration, UserView
from app.security import CSRF_COOKIE, SESSION_COOKIE

router = APIRouter(prefix="/auth", tags=["Authentication"])


def clear_cookies(response: Response) -> None:
    for cookie in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(
            cookie,
            path="/",
            secure=settings().cookie_secure,
            httponly=cookie == SESSION_COOKIE,
            samesite="lax",
        )


@router.post("/register", status_code=201, dependencies=[Depends(guest_json)])
def register_user(data: Registration, request: Request) -> RegisteredUser:
    return register(data, client_ip(request), request.state.request_id)


@router.post("/login", dependencies=[Depends(guest_json)])
def login_user(data: Credentials, request: Request, response: Response) -> LoginResult:
    grant = login(
        data, client_ip(request), request.state.request_id, request.cookies.get(SESSION_COOKIE)
    )
    config = settings()
    for cookie, token in ((SESSION_COOKIE, grant.token), (CSRF_COOKIE, grant.csrf)):
        response.set_cookie(
            cookie,
            token,
            max_age=config.session_absolute_seconds,
            path="/",
            secure=config.cookie_secure,
            httponly=cookie == SESSION_COOKIE,
            samesite="lax",
        )
    return LoginResult(user=grant.user)


@router.get("/me")
def me(principal: CurrentUser) -> UserView:
    return principal.user


@router.post("/logout", status_code=204, dependencies=[Depends(origin_guard)])
def logout_user(request: Request, csrf: CsrfHeader = None) -> Response:
    principal = authenticate(request.cookies.get(SESSION_COOKIE), required=False, touch=False)
    if principal:
        verify_csrf(principal, request.cookies.get(CSRF_COOKIE), csrf)
        try:
            logout(principal, request.state.request_id, all_sessions=False)
        except ApiError as exc:
            if exc.code != "SESSION_EXPIRED":
                raise
    response = Response(status_code=204)
    clear_cookies(response)
    return response


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, principal: CsrfUser) -> Response:
    logout(principal, request.state.request_id, all_sessions=True)
    response = Response(status_code=204)
    clear_cookies(response)
    return response
