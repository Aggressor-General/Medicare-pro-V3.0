"""Explainable clinical-risk support for education/demo use.

This module is deliberately a screening/decision-support prototype. It does
not diagnose disease and never generates an autonomous prescription.
"""
import re
from . import repositories as repo

DISCLAIMER = (
    "MediCare AI is an educational clinical decision-support feature. "
    "It does not diagnose disease, replace a clinician, or prescribe medication. "
    "Urgent/emergency findings require immediate professional assessment."
)

# These are deliberately broad screening thresholds for this educational demo,
# not clinical diagnostic criteria. The adult resting ranges below are used only
# to flag values for review and should be interpreted by a qualified clinician.


def _bp(value):
    """Return (systolic, diastolic), or (None, None) for a missing/invalid BP."""
    if value is None or str(value).strip() == "":
        return None, None
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\s*", str(value))
    if not match:
        return None, None
    return float(match.group(1)), float(match.group(2))


def _number(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def assess(v):
    findings = []
    flags = []
    considerations = []
    data_quality = []

    age = _number(v.get("age"))
    temp = _number(v.get("temperature"))
    pulse = _number(v.get("pulse_rate"))
    resp = _number(v.get("respiratory_rate"))
    spo2 = _number(v.get("oxygen_saturation"))
    sbp, dbp = _bp(v.get("blood_pressure", ""))

    # Basic data-quality checks prevent impossible values from silently being
    # interpreted as medical findings.
    ranges = [
        ("age", age, 0, 120, "Age must be between 0 and 120 years."),
        ("temperature", temp, 25, 45, "Temperature is outside the plausible screening range (25–45°C)."),
        ("pulse rate", pulse, 20, 250, "Pulse rate is outside the plausible screening range (20–250 bpm)."),
        ("respiratory rate", resp, 5, 80, "Respiratory rate is outside the plausible screening range (5–80/min)."),
        ("oxygen saturation", spo2, 50, 100, "Oxygen saturation must be between 50% and 100%."),
    ]
    invalid = False
    for _, value, low, high, message in ranges:
        if value is not None and not low <= value <= high:
            data_quality.append(message)
            invalid = True

    if v.get("blood_pressure") not in (None, "") and (sbp is None or dbp is None):
        data_quality.append("Blood pressure must be entered in the form systolic/diastolic, for example 120/80.")
        invalid = True
    elif sbp is not None and dbp is not None:
        if not (30 <= sbp <= 300 and 20 <= dbp <= 200):
            data_quality.append("Blood pressure is outside the plausible screening range.")
            invalid = True
        if sbp <= dbp:
            data_quality.append("Systolic blood pressure should be greater than diastolic blood pressure.")
            invalid = True

    if data_quality:
        findings.extend([f"DATA QUALITY: {x}" for x in data_quality])

    # Do not apply medical interpretation to impossible measurements.
    if not invalid:
        if temp is not None:
            if temp >= 39:
                findings.append("High temperature detected (>=39°C).")
            elif temp >= 38:
                findings.append("Elevated temperature detected (>=38°C).")

        if pulse is not None:
            if pulse >= 120:
                findings.append("Pulse rate is elevated relative to the adult resting screening threshold.")
            elif pulse < 50:
                findings.append("Pulse rate is below the adult resting screening threshold.")

        if resp is not None:
            if resp >= 24 or resp < 10:
                findings.append("Respiratory rate is outside a typical adult resting screening range.")

        if spo2 is not None:
            if spo2 < 90:
                flags.append("CRITICAL: Oxygen saturation below 90% — urgent clinical assessment is warranted.")
            elif spo2 < 94:
                flags.append("Oxygen saturation is below 94% — prompt clinical assessment is warranted.")

        if sbp is not None and dbp is not None:
            if sbp >= 180 or dbp >= 120:
                flags.append("CRITICAL: Very high blood pressure reading — urgent assessment is warranted, especially with concerning symptoms.")
            elif sbp >= 140 or dbp >= 90:
                findings.append("Blood pressure is elevated relative to the screening threshold.")
            elif sbp < 90 or dbp < 60:
                findings.append("Blood pressure is low relative to the screening threshold.")

    symptoms = (v.get("symptoms") or "").strip().lower()
    urgent_terms = (
        "chest pain", "severe chest pain", "difficulty breathing", "shortness of breath",
        "fainting", "unconscious", "seizure", "convulsion", "blue lips", "bluish lips",
        "severe bleeding", "vomiting blood", "coughing blood", "sudden weakness",
        "face drooping", "slurred speech", "confusion", "not waking", "loss of consciousness",
    )
    if any(term in symptoms for term in urgent_terms):
        flags.append("URGENT SYMPTOM FLAG: The reported symptom can require immediate professional assessment.")

    if age is not None and age < 18 and any(x is not None for x in (pulse, resp, spo2, sbp, dbp)):
        considerations.append("Age is below 18; adult resting screening thresholds may not apply. Pediatric assessment is required.")

    if not invalid:
        if temp is not None and temp >= 38 and symptoms:
            considerations.append("Febrile illness is a clinical consideration; history and examination are needed to determine cause.")
        if spo2 is not None and spo2 < 94:
            considerations.append("A respiratory or oxygenation problem may need evaluation; do not infer a diagnosis from this reading alone.")
        if sbp is not None and dbp is not None and (sbp >= 140 or dbp >= 90):
            considerations.append("Elevated blood pressure may need confirmation with appropriate repeat measurements and clinical evaluation.")
        if pulse is not None and pulse >= 120:
            considerations.append("An elevated pulse may have multiple causes and should be interpreted with symptoms, history and repeat measurement.")
        if resp is not None and (resp >= 24 or resp < 10):
            considerations.append("An abnormal respiratory rate warrants clinical context and repeat assessment when appropriate.")

    if invalid:
        level = "review"
        next_steps = [
            "Correct or repeat the affected measurement(s) before interpreting the screening result.",
            "Review the complete history and symptoms.",
            "A qualified clinician should make diagnostic and treatment decisions.",
        ]
    else:
        level = "urgent" if any(x.startswith(("CRITICAL", "URGENT")) for x in flags) else ("review" if findings or considerations else "routine")
        next_steps = [
            "Review the complete history and symptoms.",
            "Repeat/confirm abnormal vital signs when clinically appropriate.",
            "A qualified clinician should make diagnostic and treatment decisions.",
        ]

    if not findings and not flags and not considerations:
        considerations.append("No predefined abnormality was detected by this limited screening rule set. This does not establish that the patient is healthy.")

    return {
        "risk_level": level,
        "findings": findings,
        "risk_flags": flags,
        "clinical_considerations": considerations,
        "next_steps": next_steps,
        "medication_guidance": "No autonomous prescription is generated. Medication selection, dose, contraindications and interactions require clinician review.",
    }


def run_assessment(payload):
    result = assess(payload)
    pid = payload.get("patient_id") or None  # "" must be stored as NULL, not as a bad foreign key
    if pid and not repo.get_patient(pid):
        raise ValueError("Patient not found.")
    repo.save_ai_assessment(pid, payload, result, DISCLAIMER)
    result["disclaimer"] = DISCLAIMER
    return result
