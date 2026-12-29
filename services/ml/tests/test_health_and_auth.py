from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODELS_DIR", str(tmp_path))
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "models": {}}


def test_tc13_extract_requires_internal_key() -> None:
    assert client.post("/extract", json={"text": "sold 3 peak milk"}).status_code == 401
    assert (
        client.post(
            "/forecast",
            headers={"X-Internal-Key": "wrong"},
            json={"horizon": 7, "series": []},
        ).status_code
        == 401
    )
    # Missing key with empty body must still return 401 (TC13).
    assert client.post("/extract").status_code == 401


def test_endpoints_with_valid_key() -> None:
    headers = {"X-Internal-Key": "change-me"}
    # /extract returns 503 when no extractor manifest is staged under MODELS_DIR/extract/ (E07-S4).
    extract_resp = client.post(
        "/extract",
        headers=headers,
        json={"text": "I don sell 4 pack Peak milk, 2,500 each"},
    )
    assert extract_resp.status_code == 503
    assert extract_resp.json() == {"detail": "extraction model not loaded"}
    # /forecast is implemented in E09 and returns 200 for a valid batch.
    forecast_resp = client.post(
        "/forecast",
        headers=headers,
        json={"horizon": 9, "series": []},
    )
    assert forecast_resp.status_code == 200
    assert forecast_resp.json()["forecasts"] == []
