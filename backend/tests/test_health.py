import pytest
from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)


async def ok():
    pass


async def fail():
    raise ConnectionError


def test_live():
    assert client.get("/api/v1/health/live").json() == {"status": "ok"}


@pytest.mark.parametrize("redis_check,status,state", [(ok, 200, "ok"), (fail, 503, "down")])
def test_ready(monkeypatch, redis_check, status, state):
    monkeypatch.setattr(main.checks, "check_db", ok)
    monkeypatch.setattr(main.checks, "check_redis", redis_check)
    res = client.get("/api/v1/health/ready")
    assert (res.status_code, res.json()["redis"]) == (status, state)
