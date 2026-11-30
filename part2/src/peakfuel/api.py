"""Run: uvicorn peakfuel.api:app. PEAKFUEL_DB selects a read-only dataset."""

import logging
import os
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from peakfuel.api_models import (
    AskRequest,
    AskResponse,
    Dashboard,
    ErrorDetail,
    ErrorResponse,
    EvidenceFilters,
    EvidenceResponse,
    Filters,
    Health,
)
from peakfuel.api_service import APIError, Reader, scope_info
from peakfuel.ask import answer_question
from peakfuel.ask_provider import IntentProvider, ProviderError, provider_from_env

logger = logging.getLogger(__name__)


def create_app(
    db_path: str | Path | None = None,
    *,
    provider: IntentProvider | None = None,
) -> FastAPI:
    path = (
        db_path
        if db_path is not None
        else os.environ.get("PEAKFUEL_DB", "peakfuel.sqlite3")
    )
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        error = ErrorResponse(
            error=ErrorDetail(
                code="http_error",
                message="Route or HTTP method is not available.",
            )
        )
        return JSONResponse(status_code=exc.status_code, content=error.model_dump())

    def reject_duplicates(request: Request) -> None:
        for key in request.query_params:
            if (
                key not in ("stores", "keywords")
                and len(request.query_params.getlist(key)) > 1
            ):
                raise APIError(
                    "duplicate_filter", "Scalar query filters must occur only once."
                )

    @app.exception_handler(APIError)
    async def api_error(request: Request, exc: APIError) -> JSONResponse:
        logger.warning("api_rejected code=%s", exc.code)
        error = ErrorResponse(error=ErrorDetail(code=exc.code, message=exc.message))
        return JSONResponse(status_code=exc.status, content=error.model_dump())

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        logger.warning("api_request_validation_rejected")
        fields = [".".join(str(v) for v in e["loc"]) for e in exc.errors()]
        error = ErrorResponse(
            error=ErrorDetail(
                code="invalid_request",
                message="Check request fields, types and allowed values.",
                fields=fields,
            )
        )
        return JSONResponse(status_code=422, content=error.model_dump())

    @app.get("/health")
    def health() -> Health:
        return Health()

    @app.get("/api/dashboard")
    def dashboard(request: Request, filters: Annotated[Filters, Query()]) -> Dashboard:
        reject_duplicates(request)
        with Reader(path) as reader:
            return reader.dashboard(reader.scope(filters))

    @app.get("/api/evidence")
    def evidence(
        request: Request, filters: Annotated[EvidenceFilters, Query()]
    ) -> EvidenceResponse:
        reject_duplicates(request)
        with Reader(path) as reader:
            scope = reader.scope(filters)
            return EvidenceResponse(
                scope=scope_info(scope),
                query=reader.page(
                    scope, filters.query_id, filters.limit, filters.offset
                ),
                warnings=[
                    "known_products is database-wide; other queries use scope. "
                    "Observations include all accepted positions for stock provenance."
                ],
            )

    @app.post("/api/ask")
    async def ask(request: AskRequest) -> AskResponse:
        try:
            selected = provider if provider is not None else provider_from_env()
        except ProviderError as exc:
            raise APIError("ask_unavailable", str(exc), 503) from None
        # Validate UI filters even when the model would otherwise narrow them.
        try:
            return await answer_question(path, request, selected)
        except ProviderError as exc:
            raise APIError("provider_failed", str(exc), 502) from None

    return app


app = create_app()
