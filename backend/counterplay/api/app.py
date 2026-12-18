"""FastAPI application factory and process-lifetime data ownership."""

from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from counterplay.api.routes import ApiError, router
from counterplay.api.schemas import ErrorResponse
from counterplay.api.store import ApiDataStore, load_data_store


def _cors_origins() -> list[str]:
    configured = os.environ.get(
        "COUNTERPLAY_CORS_ORIGINS", "http://localhost:5173"
    )
    return [origin.strip() for origin in configured.split(",") if origin.strip()]


def create_app(store: ApiDataStore | None = None) -> FastAPI:
    """Create the API; injected stores bypass all processed-data file reads."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.api_store = store if store is not None else load_data_store()
        yield

    application = FastAPI(
        title="Counterplay API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.api_store = store if store is not None else ApiDataStore()

    origins = _cors_origins()
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials="*" not in origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )
    application.include_router(router)

    @application.exception_handler(ApiError)
    async def api_error_handler(_: Request, exc: ApiError) -> JSONResponse:
        body = ErrorResponse(code=exc.code, detail=exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(),
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first_error = exc.errors()[0] if exc.errors() else None
        if first_error is None:
            detail = "Request validation failed"
        else:
            location = ".".join(str(item) for item in first_error.get("loc", ()))
            message = first_error.get("msg", "invalid value")
            detail = f"{location}: {message}" if location else str(message)
        body = ErrorResponse(code="validation_error", detail=detail)
        return JSONResponse(status_code=422, content=body.model_dump())

    @application.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        _: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = {
            400: "invalid_request",
            404: "not_found",
            422: "validation_error",
            503: "data_unavailable",
        }.get(exc.status_code, "http_error")
        body = ErrorResponse(code=code, detail=str(exc.detail))
        return JSONResponse(
            status_code=exc.status_code,
            content=body.model_dump(),
            headers=exc.headers,
        )

    return application


app = create_app()