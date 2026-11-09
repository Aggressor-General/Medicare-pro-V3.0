"""Clinical and operational routes. Every route requires sign-in and a permission;
access to patient data is written to the audit trail."""
from fastapi import APIRouter, Depends, HTTPException

from . import __version__, auth
from . import repositories as repo
from . import schemas, services
from .ai import run_assessment
from .auth import Ctx, log_event

router = APIRouter(prefix="/api")


def call(fn, *args):
    """Run a service function; ValueError (business rule) -> 400, anything else -> 500."""
    try:
        return fn(*args)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail="Unexpected server error.") from e


def _redact(ctx: Ctx, patient: dict) -> dict:
    """Roles without clinical access do not see allergies / medical history."""
    if patient and not ctx.can("records.read"):
        patient = {**patient, "allergies": None, "medical_history": None}
    return patient


@router.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@router.get("/dashboard")
def dashboard(ctx: Ctx = Depends(auth.require())):
    return call(repo.dashboard_counts)


# ---- patients
@router.get("/patients")
def list_patients(search: str = "", ctx: Ctx = Depends(auth.require("patients.read"))):
    return [_redact(ctx, p) for p in call(repo.get_patients, search)]


@router.get("/patients/{pid}")
def get_patient(pid: str, ctx: Ctx = Depends(auth.require("patients.read"))):
    patient = call(repo.get_patient, pid)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found.")
    patient = _redact(ctx, patient)
    if ctx.can("records.read"):
        patient["medical_records"] = call(repo.get_medical_records, pid)
    else:
        patient["medical_records"] = []
    log_event("patient.view", ctx.ip, ctx.user, "patient", pid)
    return patient


@router.post("/patients", status_code=201)
def create_patient(body: schemas.Patient, ctx: Ctx = Depends(auth.require("patients.write"))):
    created = call(services.register_patient, body.model_dump())
    log_event("patient.create", ctx.ip, ctx.user, "patient", created["patient_id"])
    return _redact(ctx, created)


@router.delete("/patients/{pid}")
def delete_patient(pid: str, ctx: Ctx = Depends(auth.require("patients.delete"))):
    if not call(repo.get_patient, pid):
        raise HTTPException(status_code=404, detail="Patient not found.")
    call(repo.delete_patient, pid)
    log_event("patient.delete", ctx.ip, ctx.user, "patient", pid, "patient and linked records removed")
    return {"message": "Patient and related records deleted."}


# ---- doctors
@router.get("/doctors")
def list_doctors(ctx: Ctx = Depends(auth.require("doctors.read"))):
    return call(repo.get_doctors)


@router.post("/doctors", status_code=201)
def create_doctor(body: schemas.Doctor, ctx: Ctx = Depends(auth.require("doctors.write"))):
    created = call(services.register_doctor, body.model_dump())
    log_event("doctor.create", ctx.ip, ctx.user, "doctor", created["doctor_id"])
    return created


# ---- appointments
@router.get("/appointments")
def list_appointments(ctx: Ctx = Depends(auth.require("appointments.read"))):
    return call(repo.get_appointments)


@router.post("/appointments", status_code=201)
def create_appointment(body: schemas.Appointment, ctx: Ctx = Depends(auth.require("appointments.write"))):
    created = call(services.book_appointment, body.model_dump())
    log_event("appointment.create", ctx.ip, ctx.user, "appointment", created["appointment_id"])
    return created


@router.patch("/appointments/{aid}/status")
def set_appointment_status(aid: str, body: schemas.StatusUpdate, ctx: Ctx = Depends(auth.require("appointments.write"))):
    call(services.update_appointment_status, aid, body.status)
    log_event("appointment.status", ctx.ip, ctx.user, "appointment", aid, f"status={body.status}")
    return {"message": "Status updated."}


# ---- medical records (clinical roles only)
@router.get("/medical-records/{pid}")
def list_records(pid: str, ctx: Ctx = Depends(auth.require("records.read"))):
    log_event("record.view", ctx.ip, ctx.user, "patient", pid)
    return call(repo.get_medical_records, pid)


@router.post("/medical-records", status_code=201)
def create_record(body: schemas.Record, ctx: Ctx = Depends(auth.require("records.write"))):
    created = call(services.add_medical_record, body.model_dump())
    log_event("record.create", ctx.ip, ctx.user, "patient", created["patient_id"])
    return created


# ---- prescriptions (doctors write; doctors and nurses read)
@router.get("/prescriptions")
def list_prescriptions(ctx: Ctx = Depends(auth.require("prescriptions.read"))):
    log_event("prescription.list", ctx.ip, ctx.user, "prescription")
    return call(repo.get_prescriptions)


@router.post("/prescriptions", status_code=201)
def create_prescription(body: schemas.Prescription, ctx: Ctx = Depends(auth.require("prescriptions.write"))):
    created = call(services.add_prescription, body.model_dump())
    log_event("prescription.create", ctx.ip, ctx.user, "prescription", created["prescription_id"],
              f"patient={created['patient_id']}")
    return created


# ---- AI clinical support (can be switched off by an administrator)
def _ai_guard():
    if not auth.ai_enabled():
        raise HTTPException(status_code=403, detail="The AI clinical-support module is disabled by your administrator.")


@router.get("/ai/assessments")
def list_assessments(ctx: Ctx = Depends(auth.require("ai.use"))):
    _ai_guard()
    log_event("ai.history", ctx.ip, ctx.user, "ai_assessment")
    return call(repo.get_ai_assessments)


@router.post("/ai/clinical-assessment")
def clinical_assessment(body: schemas.Assessment, ctx: Ctx = Depends(auth.require("ai.use"))):
    _ai_guard()
    result = call(run_assessment, body.model_dump())
    log_event("ai.run", ctx.ip, ctx.user, "patient", body.patient_id or None, f"risk={result.get('risk_level')}")
    return result
