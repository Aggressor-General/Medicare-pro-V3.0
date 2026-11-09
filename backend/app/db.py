"""Database access that works on SQLite (development) and PostgreSQL (production).

Repositories write SQL with `?` placeholders; this module adapts them for PostgreSQL.
"""
import sqlite3
from contextlib import contextmanager

from . import config

try:  # PostgreSQL driver is optional unless DATABASE_URL is set
    import psycopg
    from psycopg.rows import dict_row
    IntegrityErrors = (sqlite3.IntegrityError, psycopg.IntegrityError)
except ImportError:  # pragma: no cover
    psycopg = None
    IntegrityErrors = (sqlite3.IntegrityError,)

SCHEMA = """
CREATE TABLE IF NOT EXISTS patients (
    patient_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    age INTEGER NOT NULL CHECK(age > 0),
    gender TEXT NOT NULL,
    blood_group TEXT NOT NULL,
    genotype TEXT NOT NULL,
    phone_number TEXT NOT NULL,
    email TEXT NOT NULL,
    allergies TEXT DEFAULT '',
    medical_history TEXT DEFAULT '',
    address TEXT DEFAULT '',
    next_of_kin TEXT DEFAULT '',
    weight {REAL} NOT NULL CHECK(weight > 0),
    height {REAL} NOT NULL CHECK(height > 0),
    created_at TEXT DEFAULT {NOW}
);
CREATE TABLE IF NOT EXISTS doctors (
    doctor_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    specialty TEXT NOT NULL,
    phone_number TEXT NOT NULL,
    email TEXT NOT NULL,
    created_at TEXT DEFAULT {NOW}
);
CREATE TABLE IF NOT EXISTS appointments (
    appointment_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    doctor_id TEXT NOT NULL,
    date TEXT NOT NULL,
    time TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Scheduled',
    FOREIGN KEY(patient_id) REFERENCES patients(patient_id),
    FOREIGN KEY(doctor_id) REFERENCES doctors(doctor_id)
);
CREATE TABLE IF NOT EXISTS medical_records (
    record_id {AUTO},
    patient_id TEXT NOT NULL,
    date TEXT NOT NULL,
    symptoms TEXT DEFAULT '',
    temperature {REAL},
    blood_pressure TEXT DEFAULT '',
    pulse_rate INTEGER,
    respiratory_rate INTEGER,
    oxygen_saturation {REAL},
    diagnosis TEXT DEFAULT '',
    treatment TEXT DEFAULT '',
    FOREIGN KEY(patient_id) REFERENCES patients(patient_id)
);
CREATE TABLE IF NOT EXISTS prescriptions (
    prescription_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    doctor_id TEXT NOT NULL,
    medication TEXT NOT NULL,
    dosage TEXT NOT NULL,
    frequency TEXT NOT NULL,
    duration TEXT NOT NULL,
    date TEXT NOT NULL,
    FOREIGN KEY(patient_id) REFERENCES patients(patient_id),
    FOREIGN KEY(doctor_id) REFERENCES doctors(doctor_id)
);
CREATE TABLE IF NOT EXISTS ai_assessments (
    assessment_id {AUTO},
    patient_id TEXT,
    created_at TEXT DEFAULT {NOW},
    inputs_json TEXT NOT NULL,
    findings_json TEXT NOT NULL,
    disclaimer TEXT NOT NULL,
    FOREIGN KEY(patient_id) REFERENCES patients(patient_id)
);
CREATE TABLE IF NOT EXISTS users (
    user_id {AUTO},
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    token_version INTEGER NOT NULL DEFAULT 0,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    last_login TEXT,
    created_at TEXT DEFAULT {NOW}
);
CREATE TABLE IF NOT EXISTS audit_log (
    audit_id {AUTO},
    created_at TEXT DEFAULT {NOW},
    user_id INTEGER,
    username TEXT,
    role TEXT,
    action TEXT NOT NULL,
    resource_type TEXT,
    resource_id TEXT,
    detail TEXT,
    ip TEXT,
    success INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL
);
"""


def is_postgres() -> bool:
    return config.DATABASE_URL.startswith(("postgres://", "postgresql://"))


def _schema_sql() -> str:
    if is_postgres():
        tokens = {
            "AUTO": "BIGSERIAL PRIMARY KEY",
            "REAL": "DOUBLE PRECISION",
            "NOW": "(to_char(timezone('utc', now()), 'YYYY-MM-DD HH24:MI:SS'))",
        }
    else:
        tokens = {"AUTO": "INTEGER PRIMARY KEY AUTOINCREMENT", "REAL": "REAL", "NOW": "CURRENT_TIMESTAMP"}
    return SCHEMA.format(**tokens)


class Connection:
    """Thin wrapper so repositories can use one style for both databases."""

    def __init__(self, raw, pg):
        self.raw, self.pg = raw, pg

    def execute(self, sql, params=()):
        if self.pg:
            sql = sql.replace("?", "%s")
        return self.raw.execute(sql, tuple(params))


@contextmanager
def get_connection():
    """Yield a connection that commits on success, rolls back on error and
    is always closed (the stdlib `with conn:` form never closes it)."""
    if is_postgres():
        if psycopg is None:  # pragma: no cover
            raise RuntimeError("DATABASE_URL is set but psycopg is not installed.")
        raw = psycopg.connect(config.DATABASE_URL, row_factory=dict_row)
    else:
        path = config.DATABASE_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = sqlite3.connect(path)
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys = ON")
    try:
        yield Connection(raw, is_postgres())
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def initialize_database():
    sql = _schema_sql()
    with get_connection() as conn:
        for statement in sql.split(";"):
            if statement.strip():
                conn.raw.execute(statement)
