from ipaddress import ip_address
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, Header, Request, Security
from fastapi.security import APIKeyCookie

from app.auth.service import Principal, authenticate, verify_csrf
from app.config import settings
from app.errors import ApiError
from app.models import Role
from app.security import CSRF_COOKIE, SESSION_COOKIE

session_cookie = APIKeyCookie(
    name=SESSION_COOKIE,
    scheme_name="SessionCookie",
    description="Phiên HttpOnly được cấp sau khi đăng nhập.",
    auto_error=False,
)
CsrfHeader = Annotated[
    str | None,
    Header(alias="X-CSRF-Token", description="Giá trị cookie rr_csrf của phiên hiện tại."),
]


def origin_guard(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is None and (referer := request.headers.get("referer")):
        try:
            parsed = urlsplit(referer)
            origin = f"{parsed.scheme}://{parsed.netloc}"
        except ValueError:
            origin = None
    if origin != settings().app_origin:
        raise ApiError(403, "ORIGIN_INVALID", "Nguồn gửi yêu cầu không được phép.")


def guest_json(request: Request) -> None:
    origin_guard(request)
    media = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media != "application/json":
        raise ApiError(422, "VALIDATION_ERROR", "Yêu cầu phải có định dạng JSON.")


def client_ip(request: Request) -> str:
    value = request.headers.get("x-real-ip") if settings().trust_proxy else None
    value = value or (request.client.host if request.client else "unknown")
    try:
        return str(ip_address(value))
    except ValueError:
        return "unknown"


def current_user(token: Annotated[str | None, Security(session_cookie)]) -> Principal:
    principal = authenticate(token)
    assert principal is not None
    return principal


CurrentUser = Annotated[Principal, Depends(current_user)]


def csrf_user(request: Request, principal: CurrentUser, csrf: CsrfHeader = None) -> Principal:
    origin_guard(request)
    verify_csrf(principal, request.cookies.get(CSRF_COOKIE), csrf)
    return principal


CsrfUser = Annotated[Principal, Depends(csrf_user)]


def require_admin(principal: Principal) -> Principal:
    if principal.user.role != Role.ADMIN:
        raise ApiError(403, "FORBIDDEN", "Bạn không có quyền quản trị.")
    return principal


def admin_user(principal: CurrentUser) -> Principal:
    return require_admin(principal)


def admin_csrf_user(principal: CsrfUser) -> Principal:
    return require_admin(principal)


AdminUser = Annotated[Principal, Depends(admin_user)]
AdminCsrfUser = Annotated[Principal, Depends(admin_csrf_user)]
