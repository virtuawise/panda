import base64
import importlib
import os

from fastapi.testclient import TestClient


def make_client(monkeypatch, tmp_path, password):
    monkeypatch.setenv("MOCK_PRINTER", "1")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_PASSWORD", password)
    monkeypatch.setenv("APP_USER", "panda")
    import app.main as main
    return TestClient(importlib.reload(main).app)  # used as a context manager below, so the mock printer starts


def basic(user, password):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()}


def test_login_required_when_password_set(monkeypatch, tmp_path):
    with make_client(monkeypatch, tmp_path, "secret") as c:
        _login_checks(c)


def _login_checks(c):
    r = c.get("/api/status")
    assert r.status_code == 401 and "Basic" in r.headers["www-authenticate"]
    assert c.get("/", headers=basic("panda", "wrong")).status_code == 401
    assert c.get("/", headers=basic("other", "secret")).status_code == 401
    assert c.get("/api/status", headers=basic("panda", "secret")).status_code == 200
    assert c.get("/healthz").status_code == 200          # health checks never need a login


def test_open_without_password(monkeypatch, tmp_path):
    with make_client(monkeypatch, tmp_path, "") as c:
        assert c.get("/api/status").status_code == 200
