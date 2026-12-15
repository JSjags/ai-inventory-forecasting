"""ML service entry point.

Scaffold: only GET /health works. `/extract` (E07) and `/forecast` (E09) are declared per
docs/api/openapi.ml.yaml and answer 501 until implemented. Both require X-Internal-Key.
"""

import secrets

from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader

from app.config import settings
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
    expected = settings.internal_api_key.encode()
    if x_internal_key is None or not secrets.compare_digest(x_internal_key.encode(), expected):
        raise HTTPException(status_code=401, detail="invalid or missing internal key")


app = FastAPI(
    title="AI Inventory Forecasting - ML Service (FastAPI)",
    version="0.1.0-draft",
)


@app.get("/health", operation_id="health", response_model=Health)
def health() -> Health:
    """Liveness plus loaded model versions (empty until E05/E07)."""
    return Health(status="ok", models={})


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
    """TODO(E07): AfroXLMR token classification. See docs/api/openapi.ml.yaml."""
    _ = payload
    raise HTTPException(status_code=501, detail="not implemented")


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
    """TODO(E09): cold-start aware daily forecasts. See docs/api/openapi.ml.yaml."""
    _ = payload
    raise HTTPException(status_code=501, detail="not implemented")
