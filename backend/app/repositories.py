"""Data-access layer: the only module that writes SQL.

Sensitive text columns are encrypted on the way in and decrypted on the way out
(see ENCRYPTED and crypto.py), so the rest of the application never handles ciphertext.
"""
import json

from . import crypto
from .db import get_connection

# Columns encrypted at rest. (Names, IDs, age, gender, blood group and numeric vitals stay
# searchable/plain at the application level - protect those with disk/database encryption
# at the hosting layer.)
ENCRYPTED = {
    "patients": ("phone_number", "email", "allergies", "medical_history", "address", "next_of_kin"),
    "appointments": ("reason",),
    "medical_records": ("symptoms", "diagnosis", "treatment"),
    "prescriptions": ("medication", "dosage", "frequency", "duration"),
    "ai_assessments": ("inputs_json", "findings_json"),
}


def _enc(table, data):
    cols = ENCRYPTED.get(table, ())
    return {k: (crypto.encrypt(v) if k in cols else v) for k, v in data.items()}


def _dec(table, row):
    if row is None:
        return None
    cols = ENCRYPTED.get(table, ())
    return {k: (crypto.decrypt(v) if k in cols else v) for k, v in row.items()}


def _rows(sql, params=()):
    with get_connection() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def _row(sql, params=()):
    with get_connection() as c:
        r = c.execute(sql, params).fetchone()
        return dict(r) if r else None


def _insert(table, data):
    """Insert a dict using explicit column names (never positional order).
    `table` and the keys always come from code, never from user input."""
    data = _enc(table, data)
    cols = ", ".join(data)
    marks = ", ".join("?" for _ in data)
    with get_connection() as c:
        c.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(data.values()))


# ---------------------------------------------------------------- patients
def insert_patient(d): _insert("patients", d)
def get_patient(pid): return _dec("patients", _row("SELECT * FROM patients WHERE patient_id=?", (pid,)))


def get_patients(search=""):
    like = f"%{search}%"
    rows = _rows(
        "SELECT * FROM patients WHERE LOWER(name) LIKE LOWER(?) OR LOWER(patient_id) LIKE LOWER(?) ORDER BY patient_id",
        (like, like),
    )
    return [_dec("patients", r) for r in rows]


def delete_patient(pid):
    """Remove a patient and everything that references them, atomically."""
    with get_connection() as c:
        for table in ("ai_assessments", "prescriptions", "appointments", "medical_records"):
            c.execute(f"DELETE FROM {table} WHERE patient_id=?", (pid,))
        c.execute("DELETE FROM patients WHERE patient_id=?", (pid,))


# ----------------------------------------------------------------- doctors
def insert_doctor(d): _insert("doctors", d)
def get_doctor(did): return _row("SELECT * FROM doctors WHERE doctor_id=?", (did,))
def get_doctors(): return _rows("SELECT * FROM doctors ORDER BY doctor_id")


# ------------------------------------------------------------ appointments
def insert_appointment(d): _insert("appointments", d)
def get_appointment(aid): return _dec("appointments", _row("SELECT * FROM appointments WHERE appointment_id=?", (aid,)))


def get_appointments():
    rows = _rows(
        "SELECT a.*, p.name AS patient_name, d.name AS doctor_name FROM appointments a "
        "JOIN patients p ON p.patient_id=a.patient_id "
        "JOIN doctors d ON d.doctor_id=a.doctor_id ORDER BY a.date, a.time"
    )
    return [_dec("appointments", r) for r in rows]


def doctor_slot_taken(doctor_id, date, time):
    return _row(
        "SELECT 1 AS x FROM appointments WHERE doctor_id=? AND date=? AND time=? AND status!='Cancelled'",
        (doctor_id, date, time),
    ) is not None


def update_appointment_status(aid, status):
    with get_connection() as c:
        c.execute("UPDATE appointments SET status=? WHERE appointment_id=?", (status, aid))


# --------------------------------------------------------- medical records
def insert_medical_record(d): _insert("medical_records", d)


def get_medical_records(pid):
    rows = _rows("SELECT * FROM medical_records WHERE patient_id=? ORDER BY date DESC, record_id DESC", (pid,))
    return [_dec("medical_records", r) for r in rows]


# ----------------------------------------------------------- prescriptions
def insert_prescription(d): _insert("prescriptions", d)
def get_prescription(rid): return _dec("prescriptions", _row("SELECT * FROM prescriptions WHERE prescription_id=?", (rid,)))


def get_prescriptions():
    rows = _rows(
        "SELECT r.*, p.name AS patient_name, d.name AS doctor_name FROM prescriptions r "
        "JOIN patients p ON p.patient_id=r.patient_id "
        "JOIN doctors d ON d.doctor_id=r.doctor_id ORDER BY r.date DESC"
    )
    return [_dec("prescriptions", r) for r in rows]


# ---------------------------------------------------------- AI assessments
def save_ai_assessment(pid, inputs, findings, disclaimer):
    row = _enc("ai_assessments", {
        "patient_id": pid, "inputs_json": json.dumps(inputs), "findings_json": json.dumps(findings), "disclaimer": disclaimer,
    })
    with get_connection() as c:
        c.execute(
            "INSERT INTO ai_assessments (patient_id, inputs_json, findings_json, disclaimer) VALUES (?,?,?,?)",
            (row["patient_id"], row["inputs_json"], row["findings_json"], row["disclaimer"]),
        )


def get_ai_assessments():
    rows = _rows("SELECT * FROM ai_assessments ORDER BY assessment_id DESC")
    out = []
    for r in rows:
        r = _dec("ai_assessments", r)
        r["inputs"] = json.loads(r.pop("inputs_json"))
        r["findings"] = json.loads(r.pop("findings_json"))
        out.append(r)
    return out


def dashboard_counts():
    tables = ("patients", "doctors", "appointments", "medical_records", "prescriptions")
    with get_connection() as c:
        return {t: c.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] for t in tables}


# ------------------------------------------------------------------- users
USER_COLUMNS = ("full_name", "role", "password_hash", "is_active", "must_change_password",
                "token_version", "failed_attempts", "locked_until", "last_login")


def insert_user(d): _insert("users", d)
def get_user(uid): return _row("SELECT * FROM users WHERE user_id=?", (uid,))
def get_user_by_username(username): return _row("SELECT * FROM users WHERE username=?", (username,))
def count_users(): return _row("SELECT COUNT(*) AS n FROM users")["n"]
def count_active_admins(): return _row("SELECT COUNT(*) AS n FROM users WHERE role='admin' AND is_active=1")["n"]


def list_users():
    return _rows(
        "SELECT user_id, username, full_name, role, is_active, must_change_password, last_login, created_at "
        "FROM users ORDER BY username"
    )


def update_user(uid, **fields):
    bad = set(fields) - set(USER_COLUMNS)
    if bad:
        raise ValueError(f"Cannot update: {', '.join(sorted(bad))}")
    sets = ", ".join(f"{k}=?" for k in fields)
    with get_connection() as c:
        c.execute(f"UPDATE users SET {sets} WHERE user_id=?", (*fields.values(), uid))


# ------------------------------------------------------------------- audit
def insert_audit(entry):
    _insert("audit_log", entry)


def get_audit(limit=200, offset=0, action="", username=""):
    where, params = [], []
    if action:
        where.append("action LIKE ?"); params.append(f"{action}%")
    if username:
        where.append("username=?"); params.append(username)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    return _rows(f"SELECT * FROM audit_log {clause} ORDER BY audit_id DESC LIMIT ? OFFSET ?", (*params, limit, offset))


# ---------------------------------------------------------------- settings
def get_setting(key, default=None):
    r = _row("SELECT setting_value FROM settings WHERE setting_key=?", (key,))
    return r["setting_value"] if r else default


def set_setting(key, value):
    with get_connection() as c:
        c.execute(
            "INSERT INTO settings (setting_key, setting_value) VALUES (?, ?) "
            "ON CONFLICT (setting_key) DO UPDATE SET setting_value = excluded.setting_value",
            (key, value),
        )
