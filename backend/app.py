"""FastAPI REST application exposing health, filters, session cost, and chat endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from backend.ai.llm_client import LLMProviderError
from backend.ai.structured import StructuredOutputError
from backend.config import Settings
from backend.data.sql_validator import SQLValidationError
from backend.models import ChatRequest, Language
from backend.orchestrator.service import OrchestratorService
from backend.resilience.rate_limiter import (
    BudgetExceededError,
    RateLimitExceededError,
    ValidationError,
)

try:
    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware
    from pydantic import BaseModel, Field

    _HAS_FASTAPI = True
except ImportError:  # pragma: no cover - optional dependency when testing without pip
    FastAPI = None  # type: ignore[assignment,misc]
    HTTPException = None  # type: ignore[assignment,misc]
    CORSMiddleware = None  # type: ignore[assignment,misc]
    BaseModel = object  # type: ignore[assignment,misc]
    Field = None  # type: ignore[assignment]
    _HAS_FASTAPI = False


@dataclass
class EndpointResult:
    """Framework-agnostic HTTP response representation for testing and adapter use."""

    status_code: int
    body: dict[str, Any]


class BackendAPIHandler:
    """Pure-Python HTTP adapter mapping REST calls to OrchestratorService."""

    def __init__(self, service: OrchestratorService | None = None) -> None:
        self.service = service or OrchestratorService()

    def health(self) -> EndpointResult:
        payload = self.service.health_status()
        status_code = 200 if payload.get("status") == "ok" else 503
        return EndpointResult(status_code=status_code, body=payload)

    def filters(self) -> EndpointResult:
        return EndpointResult(status_code=200, body=self.service.get_filter_options())

    def session_cost(self, session_id: str) -> EndpointResult:
        try:
            return EndpointResult(
                status_code=200,
                body=self.service.get_session_cost(session_id),
            )
        except ValidationError as exc:
            return EndpointResult(status_code=400, body={"detail": str(exc)})

    def chat(self, payload: dict[str, Any]) -> EndpointResult:
        if not isinstance(payload, dict):
            return EndpointResult(
                status_code=400,
                body={"detail": "Request body must be a JSON object."},
            )

        session_id = str(payload.get("session_id") or "")
        message = str(payload.get("message") or "")
        raw_hint = payload.get("language_hint")
        language_hint: Language | None = (
            raw_hint if raw_hint in ("pt", "en") else None
        )
        raw_period = payload.get("period_days")
        period_days: int | None = None
        if raw_period is not None and raw_period != "":
            try:
                period_days = int(raw_period)
            except (TypeError, ValueError):
                return EndpointResult(
                    status_code=400,
                    body={"detail": "period_days must be an integer."},
                )

        req = ChatRequest(
            session_id=session_id,
            message=message,
            language_hint=language_hint,
            region_filter=payload.get("region_filter"),
            category_filter=payload.get("category_filter"),
            period_days=period_days,
        )

        try:
            resp = self.service.handle_chat(req)
            return EndpointResult(status_code=200, body=resp.to_dict())
        except ValidationError as exc:
            return EndpointResult(status_code=400, body={"detail": str(exc)})
        except SQLValidationError as exc:
            return EndpointResult(
                status_code=400,
                body={"detail": f"SQL blocked by read-only policy: {exc}"},
            )
        except RateLimitExceededError as exc:
            return EndpointResult(status_code=429, body={"detail": str(exc)})
        except BudgetExceededError as exc:
            return EndpointResult(status_code=402, body={"detail": str(exc)})
        except (LLMProviderError, StructuredOutputError) as exc:
            return EndpointResult(status_code=502, body={"detail": str(exc)})
        except Exception as exc:  # pragma: no cover - defensive fallback
            return EndpointResult(
                status_code=500,
                body={"detail": f"Internal error: {exc}"},
            )


if _HAS_FASTAPI:

    class ChatRequestModel(BaseModel):
        session_id: str = Field(..., min_length=1, max_length=128)
        message: str = Field(..., min_length=1, max_length=2000)
        language_hint: str | None = None
        region_filter: str | None = None
        category_filter: str | None = None
        period_days: int | None = None


def create_app(settings: Settings | None = None) -> Any:
    """Create and configure the FastAPI application instance."""
    service = OrchestratorService(settings=settings or Settings.from_env())
    handler = BackendAPIHandler(service=service)

    if not _HAS_FASTAPI:
        return handler

    fastapi_app = FastAPI(
        title=service.settings.app_name,
        version="1.0.0",
        description="Bilingual (PT/EN) Analytics & What-If Simulation Orchestrator",
    )
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    fastapi_app.state.orchestrator = service
    fastapi_app.state.handler = handler

    @fastapi_app.get("/health")
    def get_health() -> dict[str, Any]:
        result = handler.health()
        if result.status_code >= 400:
            raise HTTPException(status_code=result.status_code, detail=result.body)
        return result.body

    @fastapi_app.get("/api/v1/filters")
    def get_filters() -> dict[str, Any]:
        return handler.filters().body

    @fastapi_app.get("/api/v1/session/{session_id}/cost")
    def get_session_cost(session_id: str) -> dict[str, Any]:
        result = handler.session_cost(session_id)
        if result.status_code >= 400:
            raise HTTPException(
                status_code=result.status_code,
                detail=result.body.get("detail", "Bad request"),
            )
        return result.body

    @fastapi_app.post("/api/v1/chat")
    def post_chat(body: ChatRequestModel) -> dict[str, Any]:
        payload = body.model_dump() if hasattr(body, "model_dump") else body.dict()
        result = handler.chat(payload)
        if result.status_code >= 400:
            raise HTTPException(
                status_code=result.status_code,
                detail=result.body.get("detail", "Request failed"),
            )
        return result.body

    return fastapi_app


app = create_app() if _HAS_FASTAPI else None
