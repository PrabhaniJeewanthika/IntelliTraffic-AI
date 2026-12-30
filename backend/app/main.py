import logging

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import admin, ai, auth, cameras, fines, overview, vehicles, violations
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.middleware import BodyLimitMiddleware, SecurityHeadersMiddleware

log = logging.getLogger(__name__)
_MB = 1024 * 1024


def _error(status: int, code: str, message: str, headers=None, **extra) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message, **extra}}, status_code=status, headers=headers
    )


def create_app() -> FastAPI:
    settings = get_settings()
    docs = not settings.is_production
    app = FastAPI(
        title="IntelliTraffic AI",
        version="0.1.0",
        description="Traffic violation detection and fine management. University prototype: "
        "vehicle records and payments are simulated.",
        docs_url="/api/docs" if docs else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if docs else None,
    )

    # Added last runs first.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    app.add_middleware(
        BodyLimitMiddleware,
        limit=_MB,
        upload_path="/api/ai/process-video",
        upload_limit=(settings.max_upload_mb + 1) * _MB,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        return _error(exc.status, exc.code, exc.message, exc.headers)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, "http_error", str(exc.detail), exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # `input` is left out: it could echo a password back.
        fields = [
            {
                "field": ".".join(str(p) for p in e["loc"][1:]),
                "message": e["msg"].removeprefix("Value error, "),
            }
            for e in exc.errors()
        ]
        return _error(
            422,
            "validation_error",
            "Check the highlighted fields.",
            fields=jsonable_encoder(fields),
        )

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled error", exc_info=exc)
        return _error(500, "internal_error", "Something went wrong on the server. Try again.")

    api = APIRouter(prefix="/api")
    for module in (auth, admin, vehicles, cameras, ai, violations, fines, overview):
        api.include_router(module.router)
    app.include_router(api)
    return app


app = create_app()
