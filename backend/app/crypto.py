"""Field-level encryption for patient data at rest.

Uses Fernet (AES-128-CBC + HMAC-SHA256, from the `cryptography` library) - we do not
invent our own cryptography. Keys come from FIELD_ENCRYPTION_KEY; several keys may be
supplied so a key can be rotated without losing old data.

Encrypted values are stored as  "enc:v1:<token>".  Unencrypted legacy/development
values are returned unchanged, so turning encryption on later does not break old rows.
"""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from . import config

PREFIX = "enc:v1:"
UNREADABLE = "[unreadable - check FIELD_ENCRYPTION_KEY]"


def _fernet():
    keys = config.FIELD_ENCRYPTION_KEYS
    if not keys:
        return None
    fernets = [Fernet(base64.urlsafe_b64encode(hashlib.sha256(k.encode()).digest())) for k in keys]
    return MultiFernet(fernets)


def encrypt(value):
    if value is None or value == "":
        return value
    f = _fernet()
    if f is None or str(value).startswith(PREFIX):
        return value
    return PREFIX + f.encrypt(str(value).encode()).decode()


def decrypt(value):
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value
    f = _fernet()
    if f is None:
        return UNREADABLE
    try:
        return f.decrypt(value[len(PREFIX):].encode()).decode()
    except InvalidToken:
        return UNREADABLE
