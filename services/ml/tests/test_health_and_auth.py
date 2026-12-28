from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok() -> None:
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
    # /extract remains a 501 stub until E07.
    assert (
        client.post(
            "/extract",
            headers=headers,
            json={"text": "I don sell 4 pack Peak milk, 2,500 each"},
        ).status_code
        == 501
    )
    # /forecast is implemented in E09 and returns 200 for a valid batch.
    forecast_resp = client.post(
        "/forecast",
        headers=headers,
        json={"horizon": 9, "series": []},
    )
    assert forecast_resp.status_code == 200
    assert forecast_resp.json()["forecasts"] == []
