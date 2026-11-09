"""Business rules. Validates input, enforces relationships, calls repositories."""
from . import repositories as repo
from .db import IntegrityErrors
from .validators import (
    APPOINTMENT_STATUSES, BLOOD_GROUPS, GENDERS, GENOTYPES,
    positive_float, positive_int, required, validate_blood_pressure, validate_choice,
    validate_date, validate_email, validate_phone, validate_time,
)


def _text(d, key):
    return str(d.get(key) or "").strip()


def register_patient(d):
    clean = {
        "patient_id": required(d.get("patient_id"), "Patient ID"),
        "name": required(d.get("name"), "Patient name"),
        "age": positive_int(d.get("age"), "Age"),
        "gender": validate_choice(d.get("gender"), GENDERS, "gender"),
        "blood_group": validate_choice(d.get("blood_group"), BLOOD_GROUPS, "blood group"),
        "genotype": validate_choice(d.get("genotype"), GENOTYPES, "genotype"),
        "phone_number": validate_phone(d.get("phone_number")),
        "email": validate_email(d.get("email")),
        "allergies": _text(d, "allergies"),
        "medical_history": _text(d, "medical_history"),
        "address": _text(d, "address"),
        "next_of_kin": _text(d, "next_of_kin"),
        "weight": positive_float(d.get("weight"), "Weight"),
        "height": positive_float(d.get("height"), "Height"),
    }
    if repo.get_patient(clean["patient_id"]):
        raise ValueError("Patient ID already exists.")
    try:
        repo.insert_patient(clean)
    except IntegrityErrors as e:
        raise ValueError("Could not register patient.") from e
    return repo.get_patient(clean["patient_id"])


def register_doctor(d):
    clean = {
        "doctor_id": required(d.get("doctor_id"), "Doctor ID"),
        "name": required(d.get("name"), "Doctor name"),
        "specialty": required(d.get("specialty"), "Specialty"),
        "phone_number": validate_phone(d.get("phone_number")),
        "email": validate_email(d.get("email")),
    }
    if repo.get_doctor(clean["doctor_id"]):
        raise ValueError("Doctor ID already exists.")
    repo.insert_doctor(clean)
    return repo.get_doctor(clean["doctor_id"])


def book_appointment(d):
    clean = {
        "appointment_id": required(d.get("appointment_id"), "Appointment ID"),
        "patient_id": required(d.get("patient_id"), "Patient ID"),
        "doctor_id": required(d.get("doctor_id"), "Doctor ID"),
        "date": validate_date(d.get("date")),
        "time": validate_time(d.get("time")),
        "reason": required(d.get("reason"), "Reason"),
        "status": "Scheduled",
    }
    if not repo.get_patient(clean["patient_id"]):
        raise ValueError("Patient not found.")
    if not repo.get_doctor(clean["doctor_id"]):
        raise ValueError("Doctor not found.")
    if repo.get_appointment(clean["appointment_id"]):
        raise ValueError("Appointment ID already exists.")
    if repo.doctor_slot_taken(clean["doctor_id"], clean["date"], clean["time"]):
        raise ValueError("This doctor already has an appointment at that date and time.")
    repo.insert_appointment(clean)
    return clean


def update_appointment_status(aid, status):
    status = validate_choice(status, APPOINTMENT_STATUSES, "appointment status")
    if not repo.get_appointment(aid):
        raise ValueError("Appointment not found.")
    repo.update_appointment_status(aid, status)


def add_medical_record(d):
    patient_id = required(d.get("patient_id"), "Patient ID")
    if not repo.get_patient(patient_id):
        raise ValueError("Patient not found.")
    clean = {
        "patient_id": patient_id,
        "date": validate_date(d.get("date")),
        "symptoms": _text(d, "symptoms"),
        "temperature": d.get("temperature"),
        "blood_pressure": validate_blood_pressure(d.get("blood_pressure")),
        "pulse_rate": d.get("pulse_rate"),
        "respiratory_rate": d.get("respiratory_rate"),
        "oxygen_saturation": d.get("oxygen_saturation"),
        "diagnosis": _text(d, "diagnosis"),
        "treatment": _text(d, "treatment"),
    }
    repo.insert_medical_record(clean)
    return clean


def add_prescription(d):
    clean = {
        "prescription_id": required(d.get("prescription_id"), "Prescription ID"),
        "patient_id": required(d.get("patient_id"), "Patient ID"),
        "doctor_id": required(d.get("doctor_id"), "Doctor ID"),
        "medication": required(d.get("medication"), "Medication"),
        "dosage": required(d.get("dosage"), "Dosage"),
        "frequency": required(d.get("frequency"), "Frequency"),
        "duration": required(d.get("duration"), "Duration"),
        "date": validate_date(d.get("date")),
    }
    if not repo.get_patient(clean["patient_id"]):
        raise ValueError("Patient not found.")
    if not repo.get_doctor(clean["doctor_id"]):
        raise ValueError("Doctor not found.")
    if repo.get_prescription(clean["prescription_id"]):
        raise ValueError("Prescription ID already exists.")
    repo.insert_prescription(clean)
    return clean
