"""Runs the real application against a real PostgreSQL server (embedded via `pgserver`).
Skipped automatically if pgserver is not installed."""
import pytest

pgserver = pytest.importorskip("pgserver")

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, config  # noqa: E402
from app.db import get_connection, initialize_database, is_postgres  # noqa: E402
from app.main import app  # noqa: E402

from .conftest import PASSWORD  # noqa: E402
from .test_api import APPT, DOCTOR, PATIENT  # noqa: E402


@pytest.fixture(scope="module")
def pg_url(tmp_path_factory):
    server = pgserver.get_server(tmp_path_factory.mktemp("pgdata"))
    yield server.get_uri()
    server.cleanup()


def test_full_workflow_on_postgresql(pg_url, monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", pg_url)
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", ["postgres-test-key"])
    monkeypatch.setattr(config, "SETUP_KEY", "")
    auth.login_limiter.reset(); auth.setup_limiter.reset()
    assert is_postgres()
    initialize_database()
    initialize_database()  # idempotent
    c = TestClient(app)

    assert c.post("/api/auth/setup", json={"username": "boss", "full_name": "Admin", "password": PASSWORD}).status_code == 201
    tok = c.post("/api/auth/login", json={"username": "boss", "password": PASSWORD}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {tok}"

    assert c.post("/api/patients", json=PATIENT).status_code == 201
    assert c.post("/api/doctors", json=DOCTOR).status_code == 201
    assert c.post("/api/appointments", json=APPT).status_code == 201
    assert c.post("/api/appointments", json=dict(APPT, appointment_id="A2")).status_code == 400   # double booking
    assert c.post("/api/patients", json=PATIENT).status_code == 400                               # duplicate -> no 500
    assert c.get("/api/patients?search=ADA").json()[0]["patient_id"] == "P001"                     # case-insensitive
    assert c.get("/api/appointments").json()[0]["reason"] == "Check-up"                            # decrypted join
    assert c.put("/api/settings", json={"ai_enabled": False}).status_code == 200                   # upsert
    assert c.put("/api/settings", json={"ai_enabled": True}).status_code == 200

    # clinical side as a doctor
    c.post("/api/users", json={"username": "doc1", "full_name": "Doc", "role": "doctor", "password": "Temp-Passw0rd-1"})
    t = c.post("/api/auth/login", json={"username": "doc1", "password": "Temp-Passw0rd-1"}).json()["access_token"]
    t = c.post("/api/auth/change-password", headers={"Authorization": f"Bearer {t}"},
               json={"current_password": "Temp-Passw0rd-1", "new_password": PASSWORD}).json()["access_token"]
    c.headers["Authorization"] = f"Bearer {t}"
    assert c.post("/api/medical-records", json={"patient_id": "P001", "date": "2026-10-01", "temperature": "38.2",
                                                 "blood_pressure": "130/85", "symptoms": "fever"}).status_code == 201
    r = c.post("/api/ai/clinical-assessment", json={"patient_id": "P001", "age": 34, "oxygen_saturation": 88})
    assert r.status_code == 200 and r.json()["risk_level"] == "urgent"
    assert c.post("/api/ai/clinical-assessment", json={"patient_id": "", "age": 30}).status_code == 200  # blank id -> NULL
    detail = c.get("/api/patients/P001").json()
    assert detail["medical_records"][0]["temperature"] == 38.2 and detail["medical_records"][0]["symptoms"] == "fever"

    # data really is ciphertext inside PostgreSQL
    with get_connection() as conn:
        row = conn.execute("SELECT medical_history FROM patients WHERE patient_id=?", ("P001",)).fetchone()
        assert row["medical_history"].startswith("enc:v1:")
        assert conn.execute("SELECT COUNT(*) AS n FROM audit_log").fetchone()["n"] > 5

    # cascade delete inside a PostgreSQL transaction
    c.headers["Authorization"] = f"Bearer {c.post('/api/auth/login', json={'username': 'boss', 'password': PASSWORD}).json()['access_token']}"
    assert c.delete("/api/patients/P001").status_code == 200
    assert c.get("/api/dashboard").json() == {"patients": 0, "doctors": 1, "appointments": 0, "medical_records": 0, "prescriptions": 0}
