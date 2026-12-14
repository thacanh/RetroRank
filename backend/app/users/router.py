from fastapi import APIRouter, Request, Response

from app.auth.dependencies import CsrfUser
from app.auth.router import clear_cookies
from app.schemas import PasswordChange, ProfileUpdate, UserView
from app.users.service import change_password, update_profile

router = APIRouter(prefix="/users", tags=["Account"])


@router.patch("/me")
def edit_profile(data: ProfileUpdate, request: Request, principal: CsrfUser) -> UserView:
    return update_profile(principal, data, request.state.request_id)


@router.post("/me/change-password", status_code=204)
def update_password(data: PasswordChange, request: Request, principal: CsrfUser) -> Response:
    change_password(principal, data, request.state.request_id)
    response = Response(status_code=204)
    clear_cookies(response)
    return response
