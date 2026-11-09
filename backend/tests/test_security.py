"""Role permissions, audit trail, AI switch, security headers."""
from .test_api import APPT, DOCTOR, PATIENT, seed


def actions(c, as_role, **params):
    as_role("admin")
    return c.get("/api/audit", params={"limit": 500, **params}).json()


def test_receptionist_sees_demographics_but_not_clinical_data(client, as_role):
    seed(client, as_role)
    as_role("receptionist")
    assert client.post("/api/patients", json=dict(PATIENT, patient_id="P002")).status_code == 201
    assert client.post("/api/appointments", json=APPT).status_code == 201
    p = client.get("/api/patients/P001").json()
    assert p["name"] == "Ada Obi" and p["medical_history"] is None and p["allergies"] is None
    assert client.get("/api/patients").json()[0]["medical_history"] is None
    for method, path in [("get", "/api/medical-records/P001"), ("get", "/api/prescriptions"),
                         ("get", "/api/ai/assessments"), ("get", "/api/users"), ("get", "/api/audit")]:
        assert getattr(client, method)(path).status_code == 403, path
    assert client.post("/api/ai/clinical-assessment", json={"age": 30}).status_code == 403
    assert client.post("/api/doctors", json=dict(DOCTOR, doctor_id="D9")).status_code == 403
    assert client.delete("/api/patients/P001").status_code == 403


def test_nurse_can_record_and_read_but_not_prescribe(client, as_role):
    seed(client, as_role)
    as_role("nurse")
    assert client.post("/api/medical-records", json={"patient_id": "P001", "date": "2026-10-01", "symptoms": "cough"}).status_code == 201
    assert client.get("/api/patients/P001").json()["medical_history"] == "asthma"
    rx = {"prescription_id": "R1", "patient_id": "P001", "doctor_id": "D001", "medication": "X",
          "dosage": "1", "frequency": "1", "duration": "1", "date": "2026-10-01"}
    assert client.post("/api/prescriptions", json=rx).status_code == 403
    assert client.get("/api/prescriptions").status_code == 200
    assert client.post("/api/ai/clinical-assessment", json={"age": 30}).status_code == 200


def test_only_doctor_prescribes_and_doctor_cannot_administer(client, as_role):
    seed(client, as_role)
    as_role("doctor")
    rx = {"prescription_id": "R1", "patient_id": "P001", "doctor_id": "D001", "medication": "X",
          "dosage": "1", "frequency": "1", "duration": "1", "date": "2026-10-01"}
    assert client.post("/api/prescriptions", json=rx).status_code == 201
    assert client.delete("/api/patients/P001").status_code == 403
    assert client.get("/api/users").status_code == 403
    assert client.put("/api/settings", json={"ai_enabled": False}).status_code == 403


def test_admin_manages_system_but_cannot_read_clinical_data(client, as_role):
    seed(client, as_role)
    as_role("admin")
    assert client.get("/api/medical-records/P001").status_code == 403
    assert client.get("/api/prescriptions").status_code == 403
    assert client.get("/api/ai/assessments").status_code == 403
    assert client.get("/api/patients/P001").json()["medical_history"] is None
    assert client.get("/api/users").status_code == 200 and client.get("/api/audit").status_code == 200


def test_audit_trail_records_who_did_what(client, as_role):
    seed(client, as_role)
    as_role("doctor")
    client.get("/api/patients/P001")
    client.post("/api/ai/clinical-assessment", json={"patient_id": "P001", "age": 34, "oxygen_saturation": 85})
    client.delete("/api/patients/P001")  # denied
    log = actions(client, as_role)
    seen = {(e["username"], e["action"], e["success"]) for e in log}
    assert ("doctor1", "patient.view", 1) in seen
    assert ("doctor1", "ai.run", 1) in seen
    assert ("doctor1", "access.denied", 0) in seen
    assert ("boss", "patient.create", 1) in seen and ("boss", "doctor.create", 1) in seen
    assert any(e["action"] == "auth.login" and e["success"] == 1 for e in log)
    view = next(e for e in log if e["action"] == "patient.view")
    assert view["resource_id"] == "P001" and view["ip"] and view["created_at"]


def test_failed_logins_are_audited_without_secrets(client, as_role):
    as_role("admin")
    client.headers.pop("Authorization")
    client.post("/api/auth/login", json={"username": "boss", "password": "very-wrong-pass-1"})
    client.post("/api/auth/login", json={"username": "ghost", "password": "very-wrong-pass-1"})
    log = actions(client, as_role)
    fails = [e for e in log if e["action"] == "auth.login" and e["success"] == 0]
    assert len(fails) == 2
    assert "very-wrong-pass-1" not in str(log)


def test_audit_filter_and_admin_only(client, as_role):
    seed(client, as_role)
    only = actions(client, as_role, action="patient.", username="boss")
    assert only and all(e["action"].startswith("patient.") and e["username"] == "boss" for e in only)
    as_role("doctor")
    assert client.get("/api/audit").status_code == 403


def test_ai_module_can_be_switched_off_by_admin(client, as_role):
    as_role("doctor")
    assert client.post("/api/ai/clinical-assessment", json={"age": 30}).status_code == 200
    assert client.get("/api/auth/me").json()["ai_enabled"] is True
    as_role("admin")
    assert client.put("/api/settings", json={"ai_enabled": False}).json() == {"ai_enabled": False}
    as_role("doctor")
    r = client.post("/api/ai/clinical-assessment", json={"age": 30})
    assert r.status_code == 403 and "disabled" in r.json()["detail"]
    assert client.get("/api/ai/assessments").status_code == 403
    assert client.get("/api/auth/me").json()["ai_enabled"] is False
    as_role("admin")
    client.put("/api/settings", json={"ai_enabled": True})
    as_role("doctor")
    assert client.post("/api/ai/clinical-assessment", json={"age": 30}).status_code == 200


def test_security_headers_and_no_caching_of_api(client, as_role):
    as_role("admin")
    r = client.get("/api/patients")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
