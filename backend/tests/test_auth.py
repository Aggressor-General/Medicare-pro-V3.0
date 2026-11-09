"""Sign-in, first-run setup, lockout, session control."""
from app import auth, config

from .conftest import PASSWORD, TEMP_PASSWORD, bootstrap_admin, login


def H(token):
    return {"Authorization": f"Bearer {token}"}


def test_setup_flow_and_only_once(client):
    assert client.get("/api/auth/status").json()["setup_required"] is True
    body = {"username": "Boss", "full_name": "Site Admin", "password": PASSWORD}
    r = client.post("/api/auth/setup", json=body)
    assert r.status_code == 201 and r.json()["role"] == "admin" and r.json()["username"] == "boss"
    assert PASSWORD not in r.text and "password_hash" not in r.text and "scrypt" not in r.text
    assert client.get("/api/auth/status").json()["setup_required"] is False
    assert client.post("/api/auth/setup", json=dict(body, username="second")).status_code == 409


def test_setup_rejects_weak_password_and_bad_username(client):
    for pw in ("short1", "alllettersonly", "1234567890", "boss12345678"):  # last contains the username
        r = client.post("/api/auth/setup", json={"username": "boss", "full_name": "A", "password": pw})
        assert r.status_code == 400, pw
    assert client.post("/api/auth/setup", json={"username": "a b", "full_name": "A", "password": PASSWORD}).status_code == 400


def test_setup_key_enforced_when_configured(client, monkeypatch):
    monkeypatch.setattr(config, "SETUP_KEY", "letmein-setup-key")
    body = {"username": "boss", "full_name": "A", "password": PASSWORD}
    assert client.get("/api/auth/status").json()["setup_key_required"] is True
    assert client.post("/api/auth/setup", json=dict(body, setup_key="wrong")).status_code == 403
    assert client.post("/api/auth/setup", json=dict(body, setup_key="letmein-setup-key")).status_code == 201


def test_every_data_endpoint_requires_login(client):
    for method, path in [("get", "/api/patients"), ("get", "/api/dashboard"), ("get", "/api/doctors"),
                         ("get", "/api/appointments"), ("get", "/api/prescriptions"), ("get", "/api/users"),
                         ("get", "/api/audit"), ("get", "/api/settings"), ("get", "/api/ai/assessments"),
                         ("get", "/api/medical-records/P1"), ("get", "/api/auth/me")]:
        assert getattr(client, method)(path).status_code == 401, path
    assert client.get("/api/patients", headers=H("garbage.token.value")).status_code == 401


def test_login_wrong_password_is_generic(client):
    bootstrap_admin(client)
    r1 = client.post("/api/auth/login", json={"username": "boss", "password": "wrong-password-1"})
    r2 = client.post("/api/auth/login", json={"username": "nobody", "password": "wrong-password-1"})
    assert r1.status_code == r2.status_code == 401 and r1.json() == r2.json()


def test_account_locks_after_repeated_failures(client):
    bootstrap_admin(client)
    for _ in range(config.MAX_FAILED_LOGINS):
        assert client.post("/api/auth/login", json={"username": "boss", "password": "wrong-password-1"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "boss", "password": PASSWORD})  # correct, but locked
    assert r.status_code == 429


def test_ip_rate_limit(client):
    codes = [client.post("/api/auth/login", json={"username": f"u{i}", "password": "x"}).status_code for i in range(25)]
    assert codes[0] == 401 and codes[-1] == 429


def test_temp_password_must_be_changed_before_use(client):
    admin = bootstrap_admin(client)
    r = client.post("/api/users", headers=H(admin), json={"username": "nina", "full_name": "Nina", "role": "nurse", "password": TEMP_PASSWORD})
    assert r.status_code == 201
    tok = login(client, "nina", TEMP_PASSWORD)
    assert client.get("/api/auth/me", headers=H(tok)).json()["must_change_password"] is True
    assert client.get("/api/patients", headers=H(tok)).status_code == 403
    r = client.post("/api/auth/change-password", headers=H(tok), json={"current_password": TEMP_PASSWORD, "new_password": PASSWORD})
    assert r.status_code == 200
    assert client.get("/api/patients", headers=H(tok)).status_code == 401          # old token is dead
    assert client.get("/api/patients", headers=H(r.json()["access_token"])).status_code == 200


def test_change_password_checks(client):
    admin = bootstrap_admin(client)
    assert client.post("/api/auth/change-password", headers=H(admin), json={"current_password": "nope-nope-1", "new_password": "Another-Passw0rd"}).status_code == 400
    assert client.post("/api/auth/change-password", headers=H(admin), json={"current_password": PASSWORD, "new_password": PASSWORD}).status_code == 400
    assert client.post("/api/auth/change-password", headers=H(admin), json={"current_password": PASSWORD, "new_password": "short"}).status_code == 400


def test_disabled_user_loses_access_immediately(client):
    admin = bootstrap_admin(client)
    uid = client.post("/api/users", headers=H(admin), json={"username": "rita", "full_name": "R", "role": "receptionist", "password": TEMP_PASSWORD}).json()["user_id"]
    tok = client.post("/api/auth/change-password", headers=H(login(client, "rita", TEMP_PASSWORD)),
                      json={"current_password": TEMP_PASSWORD, "new_password": PASSWORD}).json()["access_token"]
    assert client.get("/api/patients", headers=H(tok)).status_code == 200
    assert client.patch(f"/api/users/{uid}", headers=H(admin), json={"is_active": False}).status_code == 200
    assert client.get("/api/patients", headers=H(tok)).status_code == 401
    assert client.post("/api/auth/login", json={"username": "rita", "password": PASSWORD}).status_code == 401


def test_cannot_lock_the_organisation_out(client):
    admin = bootstrap_admin(client)
    me = client.get("/api/auth/me", headers=H(admin)).json()["user_id"]
    assert client.patch(f"/api/users/{me}", headers=H(admin), json={"is_active": False}).status_code == 400
    assert client.patch(f"/api/users/{me}", headers=H(admin), json={"role": "nurse"}).status_code == 400
    # a second admin may demote the first, but the LAST active admin can never be removed
    other = client.post("/api/users", headers=H(admin), json={"username": "adm2", "full_name": "A2", "role": "admin", "password": TEMP_PASSWORD}).json()["user_id"]
    tok2 = client.post("/api/auth/change-password", headers=H(login(client, "adm2", TEMP_PASSWORD)),
                       json={"current_password": TEMP_PASSWORD, "new_password": PASSWORD}).json()["access_token"]
    assert client.patch(f"/api/users/{me}", headers=H(tok2), json={"is_active": False}).status_code == 200
    assert client.patch(f"/api/users/{other}", headers=H(tok2), json={"is_active": False}).status_code == 400


def test_admin_reset_password_forces_change_and_unlocks(client):
    admin = bootstrap_admin(client)
    uid = client.post("/api/users", headers=H(admin), json={"username": "dan", "full_name": "D", "role": "doctor", "password": TEMP_PASSWORD}).json()["user_id"]
    assert client.post(f"/api/users/{uid}/reset-password", headers=H(admin), json={"new_password": "Reset-Passw0rd-9"}).status_code == 200
    tok = login(client, "dan", "Reset-Passw0rd-9")
    assert client.get("/api/auth/me", headers=H(tok)).json()["must_change_password"] is True


def test_password_hash_is_salted_and_never_returned(client):
    h1, h2 = auth.hash_password(PASSWORD), auth.hash_password(PASSWORD)
    assert h1 != h2 and h1.startswith("scrypt$") and PASSWORD not in h1
    assert auth.verify_password(PASSWORD, h1) and not auth.verify_password("other", h1)
    admin = bootstrap_admin(client)
    body = client.get("/api/users", headers=H(admin)).text
    assert PASSWORD not in body and "password_hash" not in body and "scrypt" not in body
