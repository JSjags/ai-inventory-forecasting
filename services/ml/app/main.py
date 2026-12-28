"""ML service entry point.

Implements GET /health, POST /extract (E07), and POST /forecast (E09) per
docs/api/openapi.ml.yaml. Both `/extract` and `/forecast` require
`X-Internal-Key` (thesis 3.4.11, TC13).
"""

import hmac
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings
from app.extraction import (
    ModelNotLoadedError,
    extract_note,
    get_loaded_extract_model_version,
    warmup_extractor,
)
from app.forecasting import forecast_batch, get_loaded_forecast_model_version
from app.schemas import (
    ExtractRequest,
    ExtractResponse,
    ForecastRequest,
    ForecastResponse,
    Health,
)

internal_key_header = APIKeyHeader(
    name="X-Internal-Key",
    auto_error=False,
    scheme_name="internalKey",
)


def require_internal_key(x_internal_key: str | None = Security(internal_key_header)) -> None:
    """Reject requests without the shared key (thesis 3.4.11, TC13). Constant-time compare."""
    expected_key = os.environ.get("INTERNAL_API_KEY") or settings.internal_api_key
    if x_internal_key is None or not hmac.compare_digest(
        x_internal_key.encode(), expected_key.encode()
    ):
        raise HTTPException(status_code=401, detail="invalid or missing internal key")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Preload any staged extractor manifest on startup (non-fatal if unstaged)."""
    warmup_extractor()
    yield


app = FastAPI(
    title="AI Inventory Forecasting - ML Service (FastAPI)",
    version="0.1.0-draft",
    lifespan=lifespan,
)


@app.get("/health", operation_id="health", response_model=Health)
def health() -> Health:
    """Liveness plus loaded model versions (empty until model manifests are staged)."""
    models: dict[str, str] = {}
    extract_version = get_loaded_extract_model_version()
    if extract_version is not None:
        models["extract"] = extract_version
    forecast_version = get_loaded_forecast_model_version()
    if forecast_version is not None:
        models["forecast"] = forecast_version
    return Health(status="ok", models=models)


@app.post(
    "/extract",
    operation_id="extract",
    response_model=ExtractResponse,
    dependencies=[Depends(require_internal_key)],
    responses={
        401: {"description": "Missing or wrong internal key"},
        503: {"description": "Model not loaded"},
    },
)
def extract(payload: ExtractRequest) -> ExtractResponse:
    """AfroXLMR token classification loaded from MODELS_DIR/extract/ (thesis 3.6.2, E07-S4)."""
    try:
        return extract_note(payload)
    except ModelNotLoadedError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post(
    "/forecast",
    operation_id="forecast",
    response_model=ForecastResponse,
    dependencies=[Depends(require_internal_key)],
    responses={
        401: {"description": "Missing or wrong internal key"},
    },
)
def forecast(payload: ForecastRequest) -> ForecastResponse:
    """Cold-start aware daily forecasts per thesis Section 3.6.1 and openapi.ml.yaml."""
    try:
        return forecast_batch(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
