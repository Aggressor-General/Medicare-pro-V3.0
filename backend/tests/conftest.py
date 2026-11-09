import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, config  # noqa: E402
from app.db import initialize_database  # noqa: E402
from app.main import app  # noqa: E402

PASSWORD = "Str0ng-Passw0rd!"
TEMP_PASSWORD = "Temp-Passw0rd-1"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """A client wired to a brand-new empty SQLite database for every test."""
    monkeypatch.setattr(config, "DATABASE_PATH", tmp_path / "test.db")
    monkeypatch.setattr(config, "DATABASE_URL", "")
    monkeypatch.setattr(config, "SETUP_KEY", "")
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", [])
    auth.login_limiter.reset()
    auth.setup_limiter.reset()
    initialize_database()
    return TestClient(app)


def bootstrap_admin(c):
    r = c.post("/api/auth/setup", json={"username": "boss", "full_name": "Site Admin", "password": PASSWORD})
    assert r.status_code == 201, r.text
    return login(c, "boss", PASSWORD)


def login(c, username, password):
    r = c.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture()
def as_role(client):
    """as_role('doctor') signs the shared client in as a user with that role (created on demand)."""
    tokens = {}

    def use(role):
        if "admin" not in tokens:
            tokens["admin"] = bootstrap_admin(client)
        if role not in tokens:
            client.headers["Authorization"] = f"Bearer {tokens['admin']}"
            name = f"{role}1"
            r = client.post("/api/users", json={"username": name, "full_name": f"Test {role}", "role": role, "password": TEMP_PASSWORD})
            assert r.status_code == 201, r.text
            temp = login(client, name, TEMP_PASSWORD)
            client.headers["Authorization"] = f"Bearer {temp}"
            r = client.post("/api/auth/change-password", json={"current_password": TEMP_PASSWORD, "new_password": PASSWORD})
            assert r.status_code == 200, r.text
            tokens[role] = r.json()["access_token"]
        client.headers["Authorization"] = f"Bearer {tokens[role]}"
        return client

    use.tokens = tokens
    return use
