"""Authentication, role-based permissions, rate limiting and audit logging.

Design notes
- Passwords are hashed with scrypt (memory-hard, in Python's standard library) and a
  per-user random salt. Plain passwords are never stored or logged.
- Login returns a short-lived signed token (JWT, HS256). On EVERY request the user is
  re-loaded from the database, so disabling an account or changing a password takes
  effect immediately (token_version).
- Roles follow least privilege: administrators manage users/settings/audit but do not
  read clinical data; receptionists do not see clinical history; only doctors prescribe.
"""
import base64
import hashlib
import hmac
import os
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import config
from . import repositories as repo

ROLES = ("admin", "doctor", "nurse", "receptionist")

_COMMON = {
    "patients.read", "patients.write", "doctors.read", "appointments.read", "appointments.write",
}
PERMISSIONS = {
    "admin": {"patients.read", "patients.write", "patients.delete", "doctors.read", "doctors.write",
              "appointments.read", "appointments.write", "users.manage", "audit.read", "settings.manage"},
    "doctor": _COMMON | {"records.read", "records.write", "prescriptions.read", "prescriptions.write", "ai.use"},
    "nurse": _COMMON | {"records.read", "records.write", "prescriptions.read", "ai.use"},
    "receptionist": set(_COMMON),
}

# ---------------------------------------------------------------- passwords
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2 ** 14, 8, 1
_WEAK = {"password", "password1", "password123", "1234567890", "qwerty12345", "admin12345", "letmein123", "welcome123"}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    b64 = lambda b: base64.b64encode(b).decode()
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${b64(salt)}${b64(dk)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, expected = stored.split("$")
        dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(dk, base64.b64decode(expected))
    except Exception:
        return False


_DUMMY_HASH = hash_password("dummy-password-for-timing")


def validate_password(password: str, username: str = ""):
    if len(password or "") < 10:
        raise ValueError("Password must be at least 10 characters.")
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        raise ValueError("Password must contain at least one letter and one number.")
    if password.lower() in _WEAK or (username and username.lower() in password.lower()):
        raise ValueError("Password is too easy to guess. Choose a different one.")


def normalise_username(username: str) -> str:
    u = (username or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,40}", u):
        raise ValueError("Username must be 3-40 characters: letters, numbers, dot, dash or underscore.")
    return u


# ------------------------------------------------------------------- tokens
def create_token(user: dict) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user["user_id"]), "tv": user["token_version"], "iat": now,
               "exp": now + timedelta(minutes=config.ACCESS_TOKEN_MINUTES)}
    return jwt.encode(payload, config.SECRET_KEY, algorithm="HS256")


bearer = HTTPBearer(auto_error=False)


def _unauth(msg="Session expired or invalid. Please sign in again."):
    return HTTPException(status_code=401, detail=msg, headers={"WWW-Authenticate": "Bearer"})


def _authenticate(creds: HTTPAuthorizationCredentials | None) -> dict:
    if creds is None:
        raise _unauth("Not authenticated.")
    try:
        payload = jwt.decode(creds.credentials, config.SECRET_KEY, algorithms=["HS256"])
        user = repo.get_user(int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise _unauth()
    if not user or not user["is_active"] or user["token_version"] != payload.get("tv"):
        raise _unauth()
    return user


# ------------------------------------------------------------ request context
@dataclass
class Ctx:
    user: dict
    ip: str

    def can(self, perm: str) -> bool:
        return perm in PERMISSIONS[self.user["role"]]


def client_ip(request: Request) -> str:
    if config.TRUST_PROXY:
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd:
            return fwd.split(",")[-1].strip()  # the hop added by OUR proxy, not client-supplied text
    return request.client.host if request.client else "unknown"


def require(*perms: str, allow_password_change: bool = False):
    """FastAPI dependency: the caller must be signed in and hold every listed permission."""
    def dependency(request: Request, creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Ctx:
        user = _authenticate(creds)
        ctx = Ctx(user, client_ip(request))
        if user["must_change_password"] and not allow_password_change:
            raise HTTPException(status_code=403, detail="You must change your temporary password first.")
        missing = [p for p in perms if not ctx.can(p)]
        if missing:
            log_event("access.denied", ctx.ip, user, detail=f"{request.method} {request.url.path}", success=False)
            raise HTTPException(status_code=403, detail="Your role is not permitted to do this.")
        return ctx
    return dependency


# -------------------------------------------------------------------- audit
def log_event(action, ip, user=None, resource_type=None, resource_id=None, detail="", success=True, username=None):
    """Append one line to the audit trail. Never put passwords or clinical content in `detail`."""
    repo.insert_audit({
        "user_id": user["user_id"] if user else None,
        "username": user["username"] if user else username,
        "role": user["role"] if user else None,
        "action": action,
        "resource_type": resource_type,
        "resource_id": None if resource_id is None else str(resource_id),
        "detail": detail,
        "ip": ip,
        "success": 1 if success else 0,
    })


# ------------------------------------------------------------- rate limiting
class RateLimiter:
    """Small in-memory sliding-window limiter (per server process)."""

    def __init__(self, limit: int, window_seconds: int):
        self.limit, self.window = limit, window_seconds
        self.hits = defaultdict(deque)

    def check(self, key: str):
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(status_code=429, detail="Too many attempts. Please wait a few minutes and try again.")
        q.append(now)

    def reset(self):
        self.hits.clear()


login_limiter = RateLimiter(limit=20, window_seconds=300)
setup_limiter = RateLimiter(limit=10, window_seconds=300)


def ai_enabled() -> bool:
    return repo.get_setting("ai_enabled", "true") == "true"


def public_user(user: dict) -> dict:
    return {
        "user_id": user["user_id"], "username": user["username"], "full_name": user["full_name"],
        "role": user["role"], "must_change_password": bool(user["must_change_password"]),
        "permissions": sorted(PERMISSIONS[user["role"]]),
    }
