"""ML service entry point.

Scaffold: only GET /health works. `/extract` (E07) and `/forecast` (E09) are declared per
docs/api/openapi.ml.yaml and answer 501 until implemented. Both require X-Internal-Key.
"""

import secrets

from fastapi import Depends, FastAPI, Header, HTTPException

from app.config import settings


def require_internal_key(x_internal_key: str | None = Header(default=None)) -> None:
    """Reject requests without the shared key (thesis 3.4.11, TC13). Constant-time compare."""
    expected = settings.internal_api_key.encode()
    if x_internal_key is None or not secrets.compare_digest(x_internal_key.encode(), expected):
        raise HTTPException(status_code=401, detail="invalid or missing internal key")


app = FastAPI(title="AI Inventory Forecasting - ML Service", version="0.1.0-draft")


@app.get("/health")
def health() -> dict[str, object]:
    """Liveness plus loaded model versions (empty until E05/E07)."""
    return {"status": "ok", "models": {}}


@app.post("/extract", dependencies=[Depends(require_internal_key)])
def extract() -> None:
    """TODO(E07): AfroXLMR token classification. See docs/api/openapi.ml.yaml."""
    raise HTTPException(status_code=501, detail="not implemented")


@app.post("/forecast", dependencies=[Depends(require_internal_key)])
def forecast() -> None:
    """TODO(E09): cold-start aware daily forecasts. See docs/api/openapi.ml.yaml."""
    raise HTTPException(status_code=501, detail="not implemented")
