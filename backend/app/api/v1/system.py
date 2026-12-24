"""Safe non-secret system status endpoint for foundation diagnostics."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Request

from app.core.config import Settings
from app.schemas.common import IntegrationStatus, SystemStatusResponse

router = APIRouter(prefix="/system", tags=["system"])


@router.get(
    "/status",
    response_model=SystemStatusResponse,
    summary="Non-secret runtime configuration status",
)
async def system_status(request: Request) -> SystemStatusResponse:
    """Expose non-secret configuration state for external integrations."""
    settings: Settings = request.app.state.settings

    langfuse_state: IntegrationStatus
    if settings.is_langfuse_active:
        langfuse_state = IntegrationStatus(
            name="Langfuse Observability",
            status="configured",
            summary="Tracing enabled with configured credentials.",
        )
    elif not settings.langfuse_enabled:
        langfuse_state = IntegrationStatus(
            name="Langfuse Observability",
            status="disabled",
            summary="Gracefully disabled (LANGFUSE_ENABLED=false).",
        )
    else:
        langfuse_state = IntegrationStatus(
            name="Langfuse Observability",
            status="unconfigured",
            summary="Enabled, waiting for LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY.",
        )

    integrations = [
        IntegrationStatus(
            name="JWT Authentication",
            status="configured" if settings.is_jwt_configured else "unconfigured",
            summary=(
                "Strong JWT signing secret configured."
                if settings.is_jwt_configured
                else "Set JWT_SECRET_KEY (>= 32 chars) before Phase 2 authentication."
            ),
        ),
        IntegrationStatus(
            name="Google Gemini LLM",
            status="configured" if settings.is_gemini_configured else "unconfigured",
            summary=(
                f"Configured for model {settings.gemini_model}."
                if settings.is_gemini_configured
                else "Set GEMINI_API_KEY in .env before Phase 5 LLM generation."
            ),
        ),
        langfuse_state,
        IntegrationStatus(
            name="Object Storage",
            status="configured",
            summary=(
                f"Using local storage backend ({settings.storage_path})."
                if settings.storage_backend == "local"
                else "Using S3-compatible object storage."
            ),
        ),
    ]

    return SystemStatusResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        storage_backend=settings.storage_backend,
        embedding_model=settings.embedding_model,
        embedding_dimension=settings.embedding_dimension,
        gemini_model=settings.gemini_model,
        integrations=integrations,
        timestamp=datetime.now(UTC),
    )
