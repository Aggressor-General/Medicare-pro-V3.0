"""Print fresh random secrets for a deployment.   Usage:  python scripts/generate_secrets.py

Copy the values into your host's environment settings (or a local .env file).
KEEP FIELD_ENCRYPTION_KEY SAFE AND BACKED UP: without it, encrypted patient data cannot be read.
"""
import secrets

for name in ("SECRET_KEY", "FIELD_ENCRYPTION_KEY", "SETUP_KEY", "POSTGRES_PASSWORD"):
    print(f"{name}={secrets.token_urlsafe(48 if name != 'SETUP_KEY' else 18)}")
