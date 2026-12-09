from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_ok() -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_tc13_extract_requires_internal_key() -> None:
    assert client.post("/extract").status_code == 401
    assert client.post("/forecast", headers={"X-Internal-Key": "wrong"}).status_code == 401


def test_endpoints_are_stubs_with_key() -> None:
    headers = {"X-Internal-Key": "change-me"}
    assert client.post("/extract", headers=headers).status_code == 501
