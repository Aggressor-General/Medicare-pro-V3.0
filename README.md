# MediCare Pro 3.0 — Secure Healthcare Management System

Patients, doctors, appointments, medical records, prescriptions and an optional, explainable
clinical-risk support module — with **staff login, role-based access, an audit trail, encrypted
patient data and PostgreSQL support**. Front-end and back-end are separate.

```
medicare-pro/
├── backend/                  FastAPI REST API
│   ├── app/
│   │   ├── main.py           app, CORS, security headers, startup
│   │   ├── auth.py           password hashing, login tokens, roles/permissions, audit helper, rate limit
│   │   ├── auth_api.py       /api/auth  setup · login · logout · me · change-password
│   │   ├── admin_api.py      /api/users · /api/audit · /api/settings   (administrator)
│   │   ├── api.py            clinical routes (every one requires login + permission)
│   │   ├── schemas.py        request models        services.py   business rules
│   │   ├── repositories.py   all SQL + field encryption        crypto.py   encryption
│   │   ├── db.py             SQLite (dev) / PostgreSQL (production)
│   │   ├── ai.py             rule-based clinical-risk engine (can be switched off)
│   │   └── config.py         environment settings + production safety checks
│   ├── tests/                52 tests          requirements*.txt   Dockerfile
├── frontend/                 static single-page app (HTML/CSS/vanilla JS) — login, role-aware menus
├── scripts/generate_secrets.py   prints fresh secret keys
├── docker-compose.yml        PostgreSQL + API + web, one command
└── render.yaml               Render blueprint (database + API + static site)
```

> ### Honest readiness statement
> This version has the **technical foundations** hospitals expect (authentication, least-privilege
> roles, audit logging, encryption of sensitive fields, PostgreSQL, secure deployment defaults).
> Technology alone does **not** make a system legal or safe for real patients. Before real patient
> data: complete the checklist at the bottom (legal registration, independent security test,
> clinician review of the AI rules, backups, a hosting agreement). Until then, use **fake data**.

## 1. Run it in VS Code (before deploying anywhere)

Open the `medicare-pro` folder in VS Code (**File → Open Folder**), install the *Python* extension,
then open **two terminals** (Terminal → New Terminal, and the **+** button).

**Terminal 1 — backend**
```bash
cd backend
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```
(Windows PowerShell blocking activation? Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.)
API explorer for development: http://localhost:8000/docs

**Terminal 2 — front-end**
```bash
cd frontend
python -m http.server 3000
```
Open **http://localhost:3000**. The first time you will see **"create the administrator"** — choose a
strong password (10+ characters, letter + number). Then sign in and:

1. **Staff Accounts → Add Staff Account**: create a doctor, a nurse and a receptionist (temporary password;
   each must choose their own at first sign-in).
2. **Doctors → Register Doctor** (so appointments and prescriptions have a prescriber).
3. Sign out and sign in as the doctor / receptionist and compare what each can see.
4. Back as admin, open **Audit Log** and **Settings** (AI on/off).

Development uses a local SQLite file and no encryption key (a warning is printed). To try encryption
locally, set `FIELD_ENCRYPTION_KEY` to any long text before starting the backend.

**Tests:** `cd backend && python -m pytest -q` → 52 passed (includes a run against a real PostgreSQL).

## 2. Roles — least privilege

| Permission | Admin | Doctor | Nurse | Receptionist |
|---|:-:|:-:|:-:|:-:|
| Register/search patients, view demographics | ✔ | ✔ | ✔ | ✔ |
| See allergies, medical history, vitals, diagnoses | – | ✔ | ✔ | – |
| Add medical records | – | ✔ | ✔ | – |
| View prescriptions / write prescriptions | – | ✔ / ✔ | ✔ / – | – |
| Use AI clinical support (if enabled) | – | ✔ | ✔ | – |
| Book appointments / change status | ✔ | ✔ | ✔ | ✔ |
| Register doctors | ✔ | – | – | – |
| Delete a patient | ✔ | – | – | – |
| Manage staff accounts, view audit log, settings | ✔ | – | – | – |

The server enforces this on every request; the menu merely hides what a role cannot use.

## 3. Security features

* **Passwords:** scrypt with per-user salt; policy (10+ chars, letter + number, not common, not the username).
  Temporary passwords must be changed at first sign-in. Accounts lock for 15 minutes after 5 failures; sign-in is also rate-limited per IP.
* **Sessions:** signed 30-minute tokens, re-checked against the database on every request (disabling a user or changing a password ends their sessions immediately). Browser signs out after 15 minutes idle.
* **Audit log:** who signed in (or failed), viewed a patient, added records, prescribed, ran the AI, changed accounts or settings — with time and IP. Append-only through the application.
* **Encryption at rest (field level):** patient phone, email, allergies, history, address, next of kin, appointment reasons, symptoms, diagnoses, treatments, prescriptions and AI inputs/results are stored as ciphertext (Fernet/AES + HMAC from the `cryptography` library). Supports key rotation (`FIELD_ENCRYPTION_KEY=newkey,oldkey`).
  Names, IDs, age, gender, blood group, genotype and numeric vitals stay plain so search and charts work — protect them with database/disk encryption at your host.
* **Hardening:** refuses to start in production without strong secrets, API docs disabled in production, CORS closed until you set your front-end address, security headers, `no-store` caching for API responses, parameterised SQL, HTML-escaped output, Content-Security-Policy in the page.

## 4. Deploy

**Generate secrets first:** `python scripts/generate_secrets.py` — keep `FIELD_ENCRYPTION_KEY` backed up somewhere safe. **Lose it and encrypted data is unrecoverable.**

### Docker (PostgreSQL + API + web on one machine)
```bash
cp .env.example .env        # fill in using the script above
docker compose up --build   # open http://localhost:8080
```

### Render
1. Push the folder to GitHub → Render **New → Blueprint**. It creates the database, API and static site, and generates `SECRET_KEY`, `FIELD_ENCRYPTION_KEY` and `SETUP_KEY`.
2. Set `API_BASE_URL` on `medicare-pro-web` (the API's URL) and `ALLOWED_ORIGINS` on `medicare-pro-api` (the web URL). Redeploy the web service.
3. Open the web URL → create the administrator (enter the `SETUP_KEY` shown in the API's Environment tab).
4. **Copy `FIELD_ENCRYPTION_KEY` to a safe place now.**
The blueprint uses *free* plans for testing with fake data. Free services sleep when idle and the free database is not for real records — switch to paid plans before any real use.

### Vercel (front-end only)
Import the repo, set **Root Directory** to `frontend`, add the environment variable `API_BASE_URL`; `vercel.json` supplies the build command (`sh build.sh`), output folder and headers. The back-end must run elsewhere (Render, Railway, Fly.io, a VPS, Docker).

## 5. Configuration

| Variable | Where | Meaning |
|---|---|---|
| `ENV` | backend | `production` turns on strict checks (also automatic on Render) |
| `SECRET_KEY` | backend | signs login tokens, ≥ 32 random chars (**required in production**) |
| `FIELD_ENCRYPTION_KEY` | backend | encrypts sensitive fields (**required in production; back it up**) |
| `DATABASE_URL` | backend | PostgreSQL URL; if empty a local SQLite file is used (development only) |
| `ALLOWED_ORIGINS` | backend | comma-separated front-end origins allowed by CORS |
| `SETUP_KEY` | backend | needed to create the first administrator |
| `TRUST_PROXY` | backend | `true` behind Render/nginx so audit logs show real client IPs |
| `ACCESS_TOKEN_MINUTES` | backend | session length (default 30) |
| `API_BASE_URL` | front-end build | back-end address baked into `config.js` and the CSP |

## 6. Before using real patient data — checklist
- [ ] **Legal:** register/comply under your data-protection law (e.g. Nigeria Data Protection Act 2023: data-controller registration, lawful basis, patient rights, breach process, DPO); sign agreements with each facility and your hosting provider.
- [ ] **Clinical:** doctors review and approve the AI screening rules (or leave the AI switched off in Settings).
- [ ] **Security testing:** independent penetration test; fix findings.
- [ ] **Operations:** automated database backups **and a tested restore**; encryption key stored separately; monitoring and an incident-response plan; paid hosting in an appropriate region.
- [ ] **Product:** edit/correct screens for records, password-reset by email, two-factor sign-in, data export, appointment reminders, user training and support.

## 7. History
* **3.0** – login, roles, audit log, encryption, PostgreSQL, AI on/off switch, hardened deployment, 52 tests.
* **2.1** – fixed form bug, empty patient-ID crash, cascade delete, readable errors, XSS escaping; separated front-end/back-end.
