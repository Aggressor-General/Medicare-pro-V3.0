"""Sign-in, first-run setup and password change."""
import hmac
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request

from . import auth, config, schemas
from . import repositories as repo
from .auth import Ctx, log_event

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _now():
    return datetime.now(timezone.utc)


def _bad_request(e: ValueError):
    return HTTPException(status_code=400, detail=str(e))


@router.get("/status")
def status():
    """Public: tells the front-end whether first-run setup is still needed."""
    return {"setup_required": repo.count_users() == 0, "setup_key_required": bool(config.SETUP_KEY)}


@router.post("/setup", status_code=201)
def setup(body: schemas.SetupBody, request: Request):
    """Create the FIRST administrator. Works only while no users exist."""
    ip = auth.client_ip(request)
    auth.setup_limiter.check(ip)
    if repo.count_users() > 0:
        raise HTTPException(status_code=409, detail="Setup has already been completed.")
    if config.SETUP_KEY and not hmac.compare_digest(body.setup_key, config.SETUP_KEY):
        log_event("auth.setup", ip, detail="wrong setup key", success=False)
        raise HTTPException(status_code=403, detail="Invalid setup key.")
    try:
        username = auth.normalise_username(body.username)
        auth.validate_password(body.password, username)
        if not body.full_name.strip():
            raise ValueError("Full name is required.")
    except ValueError as e:
        raise _bad_request(e)
    repo.insert_user({
        "username": username, "full_name": body.full_name.strip(), "role": "admin",
        "password_hash": auth.hash_password(body.password), "is_active": 1, "must_change_password": 0,
    })
    user = repo.get_user_by_username(username)
    log_event("auth.setup", ip, user, "user", user["user_id"], "first administrator created")
    return auth.public_user(user)


@router.post("/login")
def login(body: schemas.LoginBody, request: Request):
    ip = auth.client_ip(request)
    auth.login_limiter.check(ip)
    username = (body.username or "").strip().lower()
    user = repo.get_user_by_username(username)
    generic = HTTPException(status_code=401, detail="Invalid username or password.")

    if user is None:
        auth.verify_password(body.password, auth._DUMMY_HASH)  # same timing as a real check
        log_event("auth.login", ip, detail="unknown user", success=False, username=username[:40])
        raise generic

    if user["locked_until"] and datetime.fromisoformat(user["locked_until"]) > _now():
        log_event("auth.login", ip, user, detail="account locked", success=False)
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again later or ask an administrator.")

    if not auth.verify_password(body.password, user["password_hash"]) or not user["is_active"]:
        attempts = user["failed_attempts"] + 1
        fields = {"failed_attempts": attempts}
        if attempts >= config.MAX_FAILED_LOGINS:
            fields["locked_until"] = (_now() + timedelta(minutes=config.LOCKOUT_MINUTES)).isoformat()
            fields["failed_attempts"] = 0
        repo.update_user(user["user_id"], **fields)
        log_event("auth.login", ip, user, detail="bad password" if user["is_active"] else "disabled account", success=False)
        raise generic

    repo.update_user(user["user_id"], failed_attempts=0, locked_until=None, last_login=_now().isoformat())
    log_event("auth.login", ip, user)
    return {"access_token": auth.create_token(user), "token_type": "bearer", "user": auth.public_user(user)}


@router.get("/me")
def me(ctx: Ctx = Depends(auth.require(allow_password_change=True))):
    return {**auth.public_user(ctx.user), "ai_enabled": auth.ai_enabled()}


@router.post("/logout")
def logout(ctx: Ctx = Depends(auth.require(allow_password_change=True))):
    log_event("auth.logout", ctx.ip, ctx.user)
    return {"message": "Signed out."}


@router.post("/change-password")
def change_password(body: schemas.ChangePasswordBody, ctx: Ctx = Depends(auth.require(allow_password_change=True))):
    user = ctx.user
    if not auth.verify_password(body.current_password, user["password_hash"]):
        log_event("auth.password_change", ctx.ip, user, detail="wrong current password", success=False)
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    try:
        auth.validate_password(body.new_password, user["username"])
        if body.new_password == body.current_password:
            raise ValueError("New password must be different from the current one.")
    except ValueError as e:
        raise _bad_request(e)
    repo.update_user(user["user_id"], password_hash=auth.hash_password(body.new_password),
                     must_change_password=0, token_version=user["token_version"] + 1)
    fresh = repo.get_user(user["user_id"])
    log_event("auth.password_change", ctx.ip, fresh)
    return {"access_token": auth.create_token(fresh), "token_type": "bearer", "user": auth.public_user(fresh)}
