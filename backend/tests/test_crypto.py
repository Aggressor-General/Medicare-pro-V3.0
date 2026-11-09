"""Encryption at rest: what is in the database file vs what the API returns."""
import sqlite3

from app import config, crypto

from .test_api import PATIENT, seed


def raw_row(path, sql):
    con = sqlite3.connect(path)
    try:
        return con.execute(sql).fetchone()
    finally:
        con.close()


def test_sensitive_fields_are_ciphertext_in_the_database(client, as_role, monkeypatch):
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", ["unit-test-secret-one"])
    seed(client, as_role)
    as_role("doctor")
    client.post("/api/medical-records", json={"patient_id": "P001", "date": "2026-10-01", "symptoms": "severe headache", "diagnosis": "migraine"})
    client.post("/api/ai/clinical-assessment", json={"patient_id": "P001", "age": 34, "symptoms": "chest pain"})

    hist, phone, email = raw_row(config.DATABASE_PATH, "SELECT medical_history, phone_number, email FROM patients")
    assert all(v.startswith("enc:v1:") for v in (hist, phone, email))
    assert "asthma" not in hist and "08012345678" not in phone and "ada@example.com" not in email
    sym, diag = raw_row(config.DATABASE_PATH, "SELECT symptoms, diagnosis FROM medical_records")
    assert sym.startswith("enc:v1:") and "headache" not in sym and "migraine" not in diag
    inputs, = raw_row(config.DATABASE_PATH, "SELECT inputs_json FROM ai_assessments")
    assert inputs.startswith("enc:v1:") and "chest pain" not in inputs

    # ...yet the application reads and searches normally
    p = client.get("/api/patients/P001").json()
    assert p["medical_history"] == "asthma" and p["phone_number"] == "08012345678"
    assert p["medical_records"][0]["symptoms"] == "severe headache"
    assert client.get("/api/ai/assessments").json()[0]["inputs"]["symptoms"] == "chest pain"
    assert client.get("/api/patients?search=Ada").json()[0]["patient_id"] == "P001"


def test_key_rotation_and_wrong_key(monkeypatch):
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", ["old-key-aaaaaaaa"])
    token = crypto.encrypt("secret note")
    assert token.startswith("enc:v1:") and crypto.encrypt(token) == token  # never double-encrypted
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", ["new-key-bbbbbbbb", "old-key-aaaaaaaa"])
    assert crypto.decrypt(token) == "secret note"          # old data still readable after rotation
    assert crypto.decrypt(crypto.encrypt("fresh")) == "fresh"
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", ["completely-different"])
    assert crypto.decrypt(token) == crypto.UNREADABLE
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", [])
    assert crypto.decrypt(token) == crypto.UNREADABLE and crypto.encrypt("plain") == "plain"


def test_legacy_plaintext_rows_remain_readable_after_enabling_encryption(client, as_role, monkeypatch):
    seed(client, as_role)                                   # stored without a key
    monkeypatch.setattr(config, "FIELD_ENCRYPTION_KEYS", ["turned-on-later"])
    as_role("doctor")
    assert client.get("/api/patients/P001").json()["medical_history"] == "asthma"
