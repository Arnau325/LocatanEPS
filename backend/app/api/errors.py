import logging
from uuid import uuid4

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.application.contracts import ErrorBody, ErrorResponse
from app.application.errors import UseCaseError
from app.ports.snapshots import SnapshotUnavailable

logger = logging.getLogger(__name__)
ERROR_RESPONSES = {
    404: {"model": ErrorResponse, "description": "Recurso no encontrado"},
    422: {"model": ErrorResponse, "description": "Entrada inválida"},
    503: {"model": ErrorResponse, "description": "Snapshot indisponible"},
}


def error_response(
    request_id: str,
    status: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(error=ErrorBody(code=code, message=message, request_id=request_id))
    return JSONResponse(body.model_dump(), status_code=status, headers=headers)


def request_id(request: Request) -> str:
    request_key = getattr(request.state, "request_id", None)
    return request_key if request_key is not None else uuid4().hex


async def use_case_error(request: Request, exc: UseCaseError) -> JSONResponse:
    return error_response(request_id(request), exc.status_code, exc.code, exc.message)


async def snapshot_error(request: Request, exc: SnapshotUnavailable) -> JSONResponse:
    return error_response(request_id(request), 503, "SNAPSHOT_UNAVAILABLE", str(exc))


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    field_errors = []
    for issue in exc.errors()[:5]:
        # Omitimos los valores y el contexto de las entradas inválidas.
        location = ".".join(str(part) for part in issue["loc"][-2:])
        field_errors.append(location)
    fields = ", ".join(field_errors)
    return error_response(
        request_id(request), 422, "VALIDATION_ERROR", f"Revisa los campos de la petición: {fields}."
    )


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    return error_response(
        request_id(request),
        exc.status_code,
        "HTTP_ERROR",
        "La ruta o el método solicitado no está disponible.",
        exc.headers,
    )


async def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    identifier = request_id(request)
    logger.error("Error inesperado id=%s tipo=%s", identifier, type(exc).__name__)
    return error_response(identifier, 500, "INTERNAL_ERROR", "No se pudo completar la petición.")
