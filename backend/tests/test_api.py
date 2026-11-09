"""End-to-end API tests against a throw-away database, signed in with the right roles."""

PATIENT = {
    "patient_id": "P001", "name": "Ada Obi", "age": "34", "gender": "Female",
    "blood_group": "O+", "genotype": "AA", "phone_number": "08012345678",
    "email": "ada@example.com", "weight": "62", "height": "165",
    "allergies": "penicillin", "medical_history": "asthma",
}
DOCTOR = {
    "doctor_id": "D001", "name": "Dr. Musa", "specialty": "General Practice",
    "phone_number": "08087654321", "email": "musa@example.com",
}
APPT = {
    "appointment_id": "A001", "patient_id": "P001", "doctor_id": "D001",
    "date": "2026-11-02", "time": "10:30", "reason": "Check-up",
}


def seed(c, as_role):
    as_role("admin")
    assert c.post("/api/patients", json=PATIENT).status_code == 201
    assert c.post("/api/doctors", json=DOCTOR).status_code == 201


def test_health_and_root(client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/").json()["health"] == "/api/health"


def test_patient_search_and_detail(client, as_role):
    seed(client, as_role)
    as_role("doctor")
    assert client.get("/api/patients?search=ADA").json()[0]["patient_id"] == "P001"  # case-insensitive
    assert client.get("/api/patients?search=zzz").json() == []
    detail = client.get("/api/patients/P001").json()
    assert detail["name"] == "Ada Obi" and detail["medical_history"] == "asthma" and detail["medical_records"] == []
    assert client.get("/api/patients/NOPE").status_code == 404


def test_duplicate_and_invalid_patient_rejected(client, as_role):
    seed(client, as_role)
    r = client.post("/api/patients", json=PATIENT)
    assert r.status_code == 400 and "already exists" in r.json()["detail"]
    assert client.post("/api/patients", json=dict(PATIENT, patient_id="P002", phone_number="123")).status_code == 400


def test_appointment_flow_and_double_booking(client, as_role):
    seed(client, as_role)
    assert client.post("/api/appointments", json=APPT).status_code == 201
    clash = dict(APPT, appointment_id="A002")
    r = client.post("/api/appointments", json=clash)
    assert r.status_code == 400 and "already has an appointment" in r.json()["detail"]
    assert client.patch("/api/appointments/A001/status", json={"status": "Cancelled"}).status_code == 200
    assert client.post("/api/appointments", json=clash).status_code == 201
    assert client.patch("/api/appointments/A001/status", json={"status": "Bogus"}).status_code == 400
    assert client.post("/api/appointments", json=dict(APPT, appointment_id="A9", date="02/11/2026")).status_code == 400
    assert client.get("/api/appointments").json()[0]["reason"] == "Check-up"


def test_medical_record_blank_vitals_and_bad_bp(client, as_role):
    seed(client, as_role)
    as_role("doctor")
    ok = {"patient_id": "P001", "date": "2026-10-01", "symptoms": "cough",
          "temperature": "", "pulse_rate": "", "blood_pressure": "120/80"}
    assert client.post("/api/medical-records", json=ok).status_code == 201
    assert client.post("/api/medical-records", json=dict(ok, blood_pressure="abc")).status_code == 400
    assert client.post("/api/medical-records", json=dict(ok, temperature="80")).status_code == 422
    assert len(client.get("/api/patients/P001").json()["medical_records"]) == 1


def test_prescription_requires_real_patient_and_doctor(client, as_role):
    seed(client, as_role)
    as_role("doctor")
    rx = {"prescription_id": "R1", "patient_id": "P001", "doctor_id": "D001", "medication": "Paracetamol",
          "dosage": "500mg", "frequency": "BD", "duration": "3 days", "date": "2026-10-01"}
    assert client.post("/api/prescriptions", json=rx).status_code == 201
    assert client.post("/api/prescriptions", json=rx).status_code == 400
    assert client.post("/api/prescriptions", json=dict(rx, prescription_id="R2", doctor_id="X")).status_code == 400
    assert client.get("/api/prescriptions").json()[0]["medication"] == "Paracetamol"


def test_ai_assessment_manual_with_blank_patient_id(client, as_role):
    """Regression: the browser sends patient_id='' for a manual assessment."""
    as_role("doctor")
    r = client.post("/api/ai/clinical-assessment", json={"patient_id": "", "age": 30, "oxygen_saturation": 88})
    assert r.status_code == 200 and r.json()["risk_level"] == "urgent"
    saved = client.get("/api/ai/assessments").json()
    assert saved[0]["patient_id"] is None and saved[0]["findings"]["risk_level"] == "urgent"


def test_ai_assessment_unknown_patient_is_400(client, as_role):
    as_role("doctor")
    assert client.post("/api/ai/clinical-assessment", json={"patient_id": "NOPE", "age": 30}).status_code == 400


def test_delete_patient_cascades(client, as_role):
    """Regression: deleting a patient with linked data used to hit a foreign-key 500."""
    seed(client, as_role)
    client.post("/api/appointments", json=APPT)
    as_role("doctor")
    client.post("/api/medical-records", json={"patient_id": "P001", "date": "2026-10-01"})
    client.post("/api/ai/clinical-assessment", json={"patient_id": "P001", "age": 34})
    as_role("admin")
    assert client.delete("/api/patients/P001").status_code == 200
    assert client.get("/api/patients/P001").status_code == 404
    assert client.get("/api/dashboard").json()["appointments"] == 0
    assert client.delete("/api/patients/P001").status_code == 404


def test_dashboard_counts(client, as_role):
    seed(client, as_role)
    d = client.get("/api/dashboard").json()
    assert d["patients"] == 1 and d["doctors"] == 1
