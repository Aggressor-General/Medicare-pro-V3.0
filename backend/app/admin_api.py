"""Administrator functions: staff accounts, audit trail, system settings."""
from fastapi import APIRouter, Depends, HTTPException

from . import auth, schemas
from . import repositories as repo
from .auth import Ctx, log_event
from .db import IntegrityErrors

router = APIRouter(prefix="/api", tags=["admin"])


def _bad(e: ValueError):
    return HTTPException(status_code=400, detail=str(e))


@router.get("/users")
def list_users(ctx: Ctx = Depends(auth.require("users.manage"))):
    return repo.list_users()


@router.post("/users", status_code=201)
def create_user(body: schemas.UserCreate, ctx: Ctx = Depends(auth.require("users.manage"))):
    try:
        username = auth.normalise_username(body.username)
        if body.role not in auth.ROLES:
            raise ValueError(f"Role must be one of: {', '.join(auth.ROLES)}.")
        if not body.full_name.strip():
            raise ValueError("Full name is required.")
        auth.validate_password(body.password, username)
    except ValueError as e:
        raise _bad(e)
    if repo.get_user_by_username(username):
        raise HTTPException(status_code=400, detail="That username is already taken.")
    try:
        repo.insert_user({
            "username": username, "full_name": body.full_name.strip(), "role": body.role,
            "password_hash": auth.hash_password(body.password), "is_active": 1, "must_change_password": 1,
        })
    except IntegrityErrors:
        raise HTTPException(status_code=400, detail="That username is already taken.")
    user = repo.get_user_by_username(username)
    log_event("user.create", ctx.ip, ctx.user, "user", user["user_id"], f"role={body.role}")
    return {k: user[k] for k in ("user_id", "username", "full_name", "role", "is_active")}


@router.patch("/users/{uid}")
def update_user(uid: int, body: schemas.UserUpdate, ctx: Ctx = Depends(auth.require("users.manage"))):
    target = repo.get_user(uid)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    changes = {}
    if body.full_name is not None:
        if not body.full_name.strip():
            raise HTTPException(status_code=400, detail="Full name is required.")
        changes["full_name"] = body.full_name.strip()
    if body.role is not None and body.role != target["role"]:
        if body.role not in auth.ROLES:
            raise HTTPException(status_code=400, detail=f"Role must be one of: {', '.join(auth.ROLES)}.")
        changes["role"] = body.role
    if body.is_active is not None and int(body.is_active) != target["is_active"]:
        changes["is_active"] = int(body.is_active)

    # safety rails: do not lock the organisation out of its own system
    if uid == ctx.user["user_id"] and ("role" in changes or "is_active" in changes):
        raise HTTPException(status_code=400, detail="You cannot change your own role or disable your own account.")
    leaving_admin = target["role"] == "admin" and target["is_active"] and (
        changes.get("role", "admin") != "admin" or changes.get("is_active", 1) == 0)
    if leaving_admin and repo.count_active_admins() <= 1:
        raise HTTPException(status_code=400, detail="At least one active administrator is required.")

    if "role" in changes or "is_active" in changes:
        changes["token_version"] = target["token_version"] + 1  # ends their current sessions
    if changes:
        repo.update_user(uid, **changes)
        shown = ", ".join(f"{k}={v}" for k, v in changes.items() if k != "token_version")
        log_event("user.update", ctx.ip, ctx.user, "user", uid, shown)
    return {"message": "User updated."}


@router.post("/users/{uid}/reset-password")
def reset_password(uid: int, body: schemas.ResetPasswordBody, ctx: Ctx = Depends(auth.require("users.manage"))):
    target = repo.get_user(uid)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    try:
        auth.validate_password(body.new_password, target["username"])
    except ValueError as e:
        raise _bad(e)
    repo.update_user(uid, password_hash=auth.hash_password(body.new_password), must_change_password=1,
                     token_version=target["token_version"] + 1, failed_attempts=0, locked_until=None)
    log_event("user.reset_password", ctx.ip, ctx.user, "user", uid)
    return {"message": "Temporary password set. The user must change it at next sign-in."}


@router.get("/audit")
def audit_trail(limit: int = 200, offset: int = 0, action: str = "", username: str = "",
                ctx: Ctx = Depends(auth.require("audit.read"))):
    limit = max(1, min(limit, 500))
    return repo.get_audit(limit, max(0, offset), action.strip(), username.strip().lower())


@router.get("/settings")
def get_settings(ctx: Ctx = Depends(auth.require())):
    return {"ai_enabled": auth.ai_enabled()}


@router.put("/settings")
def update_settings(body: schemas.SettingsUpdate, ctx: Ctx = Depends(auth.require("settings.manage"))):
    repo.set_setting("ai_enabled", "true" if body.ai_enabled else "false")
    log_event("settings.update", ctx.ip, ctx.user, "setting", "ai_enabled", f"ai_enabled={body.ai_enabled}")
    return {"ai_enabled": body.ai_enabled}
