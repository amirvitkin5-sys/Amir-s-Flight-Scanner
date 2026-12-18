import base64

from fastapi.testclient import TestClient

from app.config import get_settings


def _client(monkeypatch, **env):
    for k in ("APP_PASSWORD", "APP_USERNAME", "REQUIRE_PASSWORD", "RENDER"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    from app.main import app
    return TestClient(app)


def _basic(u, p):
    return {"Authorization": "Basic " + base64.b64encode(f"{u}:{p}".encode()).decode()}


def test_open_locally_without_password(monkeypatch):
    with _client(monkeypatch) as c:
        assert c.get("/api/status").status_code == 200


def test_cloud_without_password_is_locked(monkeypatch):
    with _client(monkeypatch, RENDER="true") as c:
        assert c.get("/").status_code == 503
        assert c.get("/api/searches").status_code == 503
        assert c.get("/healthz").status_code == 200


def test_password_required_and_checked(monkeypatch):
    with _client(monkeypatch, RENDER="true", APP_USERNAME="amir", APP_PASSWORD="s3cret-Pass") as c:
        r = c.get("/api/searches")
        assert r.status_code == 401 and "Basic" in r.headers["www-authenticate"]
        assert c.get("/docs").status_code == 401
        assert c.get("/static/app.js").status_code == 401
        assert c.get("/api/searches", headers=_basic("amir", "wrong")).status_code == 401
        assert c.get("/api/searches", headers=_basic("amir", "s3cret-Pass")).status_code == 200
        assert c.get("/healthz").status_code == 200


def test_email_delivery_opt_out_even_with_smtp_credentials(monkeypatch):
    with _client(monkeypatch, ENABLE_EMAIL_DELIVERY="false", SMTP_USER="synthetic",
                 SMTP_PASSWORD="unused-fixture", ALERT_EMAIL_TO="nobody@example.invalid") as c:
        status = c.get("/api/status").json()
        assert status["active_providers"] == ["mock"]
        assert status["email"] == {"enabled": False, "configured": False, "provider": "smtp", "to": None}
        assert c.post("/api/test-email").status_code == 400
