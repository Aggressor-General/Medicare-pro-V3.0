"""Pydantic request models (FastAPI validates every request body against these)."""
from typing import ClassVar, Optional

from pydantic import AliasChoices, BaseModel, Field, field_validator


def _blank_to_none(v):
    return None if isinstance(v, str) and not v.strip() else v


class _BlankIsNone(BaseModel):
    """Browsers send '' for empty inputs; treat that as 'not provided'."""

    _blank_fields: ClassVar[tuple] = ()

    @field_validator("*", mode="before")
    @classmethod
    def _convert(cls, v, info):
        optional_fields = cls._blank_fields
        return _blank_to_none(v) if info.field_name in optional_fields else v


class Patient(BaseModel):
    patient_id: str
    name: str
    age: int
    gender: str
    blood_group: str
    genotype: str
    phone_number: str
    email: str
    allergies: str = ""
    medical_history: str = ""
    address: str = ""
    next_of_kin: str = ""
    weight: float
    height: float


class Doctor(BaseModel):
    doctor_id: str
    name: str
    specialty: str
    phone_number: str
    email: str


class Appointment(BaseModel):
    appointment_id: str
    patient_id: str
    doctor_id: str
    date: str
    time: str
    reason: str


class StatusUpdate(BaseModel):
    status: str


class Record(_BlankIsNone):
    _blank_fields: ClassVar[tuple] = ("temperature", "pulse_rate", "respiratory_rate", "oxygen_saturation")
    patient_id: str
    date: str
    symptoms: str = ""
    temperature: Optional[float] = Field(default=None, ge=25, le=45)
    blood_pressure: str = ""
    pulse_rate: Optional[int] = Field(default=None, ge=20, le=250)
    respiratory_rate: Optional[int] = Field(default=None, ge=5, le=80)
    oxygen_saturation: Optional[float] = Field(default=None, ge=50, le=100)
    diagnosis: str = ""
    treatment: str = ""


class Prescription(BaseModel):
    prescription_id: str
    patient_id: str
    doctor_id: str
    medication: str
    dosage: str
    frequency: str
    duration: str
    date: str


class Assessment(_BlankIsNone):
    _blank_fields: ClassVar[tuple] = (
        "patient_id", "age", "temperature", "pulse_rate",
        "respiratory_rate", "oxygen_saturation", "gender",
    )
    patient_id: Optional[str] = None
    age: Optional[int] = Field(default=None, ge=0, le=120)
    gender: Optional[str] = Field(default=None, validation_alias=AliasChoices("gender", "sex"))
    symptoms: str = ""
    symptom_duration: str = ""
    temperature: Optional[float] = Field(default=None, ge=25, le=45)
    blood_pressure: str = ""
    pulse_rate: Optional[int] = Field(default=None, ge=20, le=250)
    respiratory_rate: Optional[int] = Field(default=None, ge=5, le=80)
    oxygen_saturation: Optional[float] = Field(default=None, ge=50, le=100)
    allergies: str = ""
    medical_history: str = ""
    current_medications: str = ""


# ------------------------------------------------------------ auth & admin
class LoginBody(BaseModel):
    username: str
    password: str


class SetupBody(BaseModel):
    username: str
    full_name: str
    password: str
    setup_key: str = ""


class ChangePasswordBody(BaseModel):
    current_password: str
    new_password: str


class UserCreate(BaseModel):
    username: str
    full_name: str
    role: str
    password: str


class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None


class ResetPasswordBody(BaseModel):
    new_password: str


class SettingsUpdate(BaseModel):
    ai_enabled: bool
