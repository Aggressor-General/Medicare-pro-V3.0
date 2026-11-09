"""Central configuration, read from environment variables.

Development (default) works with no settings at all.
Production (ENV=production, or running on Render) REFUSES to start unless the
security-critical values below are set, so a misconfigured deploy fails loudly
instead of running insecurely.

SECRET_KEY            signs login tokens (>= 32 random characters)         [required in production]
FIELD_ENCRYPTION_KEY  encrypts sensitive patient fields at rest. Any long random
                      secret. Comma-separate several to rotate keys (first is
                      used to encrypt, all can decrypt). BACK THIS UP: without it
                      encrypted data cannot be read.                         [required in production]
SETUP_KEY             one-time key required to create the first administrator
DATABASE_URL          PostgreSQL URL. If empty, SQLite at DATABASE_PATH is used.
DATABASE_PATH         SQLite file (development / demo only)
ALLOWED_ORIGINS       comma-separated front-end origins allowed by CORS
ACCESS_TOKEN_MINUTES  login session length (default 30)
TRUST_PROXY           "true" when behind a reverse proxy (Render, nginx) so the
                      real client IP is recorded in the audit log
"""
import logging
import os
import secrets
from pathlib import Path

log = logging.getLogger("medicare")

BASE_DIR = Path(__file__).resolve().parent.parent

ENV = os.getenv("ENV", "development").strip().lower()
IS_PRODUCTION = ENV == "production" or bool(os.getenv("RENDER"))

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", BASE_DIR / "data" / "medicare.db"))

SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
FIELD_ENCRYPTION_KEYS = [k.strip() for k in os.getenv("FIELD_ENCRYPTION_KEY", "").split(",") if k.strip()]
SETUP_KEY = os.getenv("SETUP_KEY", "").strip()
TRUST_PROXY = os.getenv("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes")

ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "30"))
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15

_origins = [o.strip().rstrip("/") for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip()] or ["*"]

if IS_PRODUCTION:
    if len(SECRET_KEY) < 32:
        raise RuntimeError("SECRET_KEY must be set to at least 32 random characters in production.")
    if not FIELD_ENCRYPTION_KEYS:
        raise RuntimeError("FIELD_ENCRYPTION_KEY must be set in production (patient data is encrypted with it).")
    if "*" in _origins:
        log.warning("ALLOWED_ORIGINS is '*' in production: cross-origin browser access is BLOCKED until you set it.")
        _origins = []
else:
    if not SECRET_KEY:
        SECRET_KEY = secrets.token_urlsafe(48)  # fine for development: sessions end when the server restarts
    if not FIELD_ENCRYPTION_KEYS:
        log.warning("FIELD_ENCRYPTION_KEY not set: patient fields are stored UNENCRYPTED (development only).")

ALLOWED_ORIGINS = _origins
