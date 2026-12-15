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


def test_endpoints_are_stubs_with_key() -> None:
    headers = {"X-Internal-Key": "change-me"}
    assert (
        client.post(
            "/extract",
            headers=headers,
            json={"text": "I don sell 4 pack Peak milk, 2,500 each"},
        ).status_code
        == 501
    )
    assert (
        client.post(
            "/forecast",
            headers=headers,
            json={"horizon": 9, "series": []},
        ).status_code
        == 501
    )
