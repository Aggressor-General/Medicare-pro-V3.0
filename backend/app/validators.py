"""Input validation helpers. Each raises ValueError with a readable message,
which the API layer turns into an HTTP 400 response."""
import re
from datetime import date, datetime

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-")
GENOTYPES = ("AA", "AS", "SS", "AC", "SC")
GENDERS = ("Male", "Female")
APPOINTMENT_STATUSES = ("Scheduled", "Confirmed", "Completed", "Cancelled")


def required(value, field):
    value = str(value if value is not None else "").strip()
    if not value:
        raise ValueError(f"{field} is required.")
    return value


def positive_int(value, field):
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a whole number.")
    if n <= 0:
        raise ValueError(f"{field} must be greater than 0.")
    return n


def positive_float(value, field):
    try:
        n = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number.")
    if n <= 0:
        raise ValueError(f"{field} must be greater than 0.")
    return n


def validate_choice(value, choices, field):
    value = str(value or "").strip()
    if value not in choices:
        raise ValueError(f"Invalid {field}. Choose one of: {', '.join(choices)}")
    return value


def validate_phone(value):
    value = required(value, "Phone number")
    if not re.fullmatch(r"0\d{10}", value):
        raise ValueError("Phone number must be an 11-digit number starting with 0.")
    return value


def validate_email(value):
    value = required(value, "Email")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise ValueError("Enter a valid email address.")
    return value


def validate_date(value, field="Date"):
    value = required(value, field)
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"{field} must be in YYYY-MM-DD format.")
    return value


def validate_time(value, field="Time"):
    value = required(value, field)
    try:
        datetime.strptime(value, "%H:%M")
    except ValueError:
        raise ValueError(f"{field} must be in HH:MM format.")
    return value


def validate_blood_pressure(value):
    """Optional field: empty is allowed, otherwise must look like 120/80."""
    value = str(value or "").strip()
    if not value:
        return ""
    m = re.fullmatch(r"(\d{2,3})\s*/\s*(\d{2,3})", value)
    if not m or int(m.group(1)) <= int(m.group(2)):
        raise ValueError("Blood pressure must be systolic/diastolic, for example 120/80.")
    return f"{int(m.group(1))}/{int(m.group(2))}"
