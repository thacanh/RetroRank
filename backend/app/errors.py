from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict[str, str]]


class ErrorEnvelope(BaseModel):
    error: ErrorBody
    request_id: str


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, retry_after: int | None = None):
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


def envelope(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorEnvelope(
        error=ErrorBody(code=code, message=message, details=details or []),
        request_id=getattr(request.state, "request_id", ""),
    )
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


async def api_error(request: Request, exc: ApiError) -> JSONResponse:
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    return envelope(request, exc.status, exc.code, exc.message, headers=headers)


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {
            "field": str(error["loc"][1])
            if error["type"] != "extra_forbidden" and len(error["loc"]) > 1
            else "request",
            "type": error["type"],
        }
        for error in exc.errors()
    ]
    return envelope(request, 422, "VALIDATION_ERROR", "Dữ liệu gửi lên chưa hợp lệ.", details)


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
    return envelope(request, exc.status_code, code, "Không thể xử lý yêu cầu.", headers=exc.headers)


async def database_error(request: Request, exc: OperationalError) -> JSONResponse:
    return envelope(request, 503, "DATABASE_UNAVAILABLE", "Cơ sở dữ liệu tạm thời chưa sẵn sàng.")


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return envelope(request, 500, "INTERNAL_ERROR", "Hệ thống gặp sự cố khi xử lý yêu cầu.")


COMMON_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: {"model": ErrorEnvelope} for status in (401, 403, 404, 409, 422, 429, 503)
}
