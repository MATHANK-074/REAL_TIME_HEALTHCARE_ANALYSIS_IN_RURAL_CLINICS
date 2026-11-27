from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Optional, List, Any
from datetime import datetime, date
from decimal import Decimal

# Base model to handle MongoDB ObjectId as string
class MongoBaseModel(BaseModel):
    id: Optional[str] = None

    model_config = {
        "from_attributes": True,
        "protected_namespaces": ()
    }


# Location Schemas
class DistrictBase(BaseModel):
    name: str

class DistrictCreate(DistrictBase):
    pass

class District(DistrictBase, MongoBaseModel):
    created_at: datetime

class SubDistrictBase(BaseModel):
    name: str
    district_id: str

class SubDistrictCreate(SubDistrictBase):
    pass

class SubDistrict(SubDistrictBase, MongoBaseModel):
    created_at: datetime

class VillageBase(BaseModel):
    name: str
    subdistrict_id: str

class VillageCreate(VillageBase):
    pass

class Village(VillageBase, MongoBaseModel):
    created_at: datetime


# Area Schemas (New)
class AreaBase(BaseModel):
    name: str
    village_id: str

class AreaCreate(AreaBase):
    pass

class Area(AreaBase, MongoBaseModel):
    created_at: datetime


# Clinic Schemas (New)
class ClinicBase(BaseModel):
    clinic_code: str
    clinic_name: str
    district_id: str
    subdistrict_id: str
    village_id: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    address: Optional[str] = None
    contact_number: Optional[str] = None
    is_active: Optional[bool] = True

class ClinicCreate(ClinicBase):
    pass

class Clinic(ClinicBase, MongoBaseModel):
    pass


# User Schemas
class UserBase(BaseModel):
    name: str
    email: str
    role: str
    phone: Optional[str] = None
    district_id: Optional[str] = None
    subdistrict_id: Optional[str] = None
    village_id: Optional[str] = None
    area_id: Optional[str] = None
    clinic_id: Optional[str] = None
    qualification: Optional[str] = None
    patient_id: Optional[str] = None

class UserCreate(UserBase):
    password: str

class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    district_id: Optional[str] = None
    subdistrict_id: Optional[str] = None
    village_id: Optional[str] = None
    area_id: Optional[str] = None
    clinic_id: Optional[str] = None
    qualification: Optional[str] = None
    is_active: Optional[bool] = None

class User(UserBase, MongoBaseModel):
    is_active: Optional[bool] = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

class UserLogin(BaseModel):
    email: str
    password: str

class Token(BaseModel):
    access_token: str
    token_type: str
    role: str
    name: str
    email: str

class TokenData(BaseModel):
    email: Optional[str] = None
    role: Optional[str] = None


# Patient Schemas
class PatientBase(BaseModel):
    name: str
    age: int = Field(..., ge=0, le=120)
    gender: str
    phone: Optional[str] = None
    village_id: Optional[str] = None
    area_id: Optional[str] = None
    clinic_id: Optional[str] = None
    address: Optional[str] = None
    blood_group: Optional[str] = None
    emergency_contact: Optional[str] = None
    existing_disease: Optional[str] = None
    allergies: Optional[str] = None
    idempotency_key: Optional[str] = None
    created_at: Optional[datetime] = None

    @field_validator("name")
    @classmethod
    def validate_patient_name(cls, v: str) -> str:
        cleaned = (v or "").strip()
        if len(cleaned) < 2:
            raise ValueError("Patient name must be at least 2 characters.")
        return cleaned

    @field_validator("gender")
    @classmethod
    def validate_gender(cls, v: str) -> str:
        normalized = (v or "").strip().capitalize()
        if normalized not in ("Male", "Female", "Other"):
            raise ValueError("Gender must be Male, Female, or Other.")
        return normalized

class PatientCreate(PatientBase):
    pass

class Patient(PatientBase, MongoBaseModel):
    patient_code: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    village: Optional[Any] = None
    subdistrict: Optional[Any] = None
    district: Optional[Any] = None
    area_name: Optional[str] = None
    clinic_name: Optional[str] = None
    assigned_nurse: Optional[str] = None
    assigned_doctor: Optional[str] = None


# Health Record Schemas
class HealthRecordBase(BaseModel):
    patient_id: str
    weight: Optional[Decimal] = Field(default=None, ge=1, le=200)
    height: Optional[Decimal] = None
    bmi: Optional[Decimal] = Field(default=None, ge=10, le=70)
    blood_pressure: Optional[str] = None
    systolic_bp: Optional[int] = Field(default=None, ge=50, le=250)
    diastolic_bp: Optional[int] = Field(default=None, ge=30, le=150)
    heart_rate: Optional[int] = Field(default=None, ge=30, le=180)
    temperature: Optional[Decimal] = None
    spo2: Optional[int] = Field(default=None, ge=50, le=100)
    respiratory_rate: Optional[int] = Field(default=None, ge=6, le=60)
    blood_glucose: Optional[int] = Field(default=None, ge=20, le=600)
    blood_sugar_fasting: Optional[Decimal] = Field(default=None, ge=20, le=600)
    blood_sugar_random: Optional[Decimal] = Field(default=None, ge=20, le=600)
    cholesterol: Optional[int] = Field(default=None, ge=50, le=500)
    insulin: Optional[int] = Field(default=None, ge=0, le=1000)
    pregnancies: Optional[int] = Field(default=0, ge=0, le=20)
    smoking_status: Optional[str] = 'NEVER'
    symptoms: Optional[str] = None
    clinical_notes: Optional[str] = None
    review_status: Optional[str] = 'PENDING_REVIEW'
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    doctor_notes: Optional[str] = None
    recorded_at: Optional[datetime] = None
    idempotency_key: Optional[str] = None

    @field_validator("height")
    @classmethod
    def validate_height(cls, v):
        if v is None:
            return v
        val = float(v)
        if not ((0.4 <= val <= 2.5) or (40 <= val <= 250)):
            raise ValueError("Height must be between 40–250 cm (or 0.4–2.5 m).")
        return v

    @field_validator("temperature")
    @classmethod
    def validate_temperature(cls, v):
        if v is None:
            return v
        val = float(v)
        if not ((32 <= val <= 43) or (90 <= val <= 108)):
            raise ValueError("Temperature must be between 90–108 °F (or 32–43 °C).")
        return v

    @model_validator(mode="after")
    def validate_bp_consistency(self):
        sys_bp = self.systolic_bp
        dia_bp = self.diastolic_bp
        if self.blood_pressure and "/" in self.blood_pressure:
            try:
                parts = self.blood_pressure.split("/", 1)
                parsed_sys = int(parts[0].strip())
                parsed_dia = int(parts[1].strip())
                if not (50 <= parsed_sys <= 250):
                    raise ValueError("Systolic BP must be between 50 and 250 mmHg.")
                if not (30 <= parsed_dia <= 150):
                    raise ValueError("Diastolic BP must be between 30 and 150 mmHg.")
                sys_bp = sys_bp if sys_bp is not None else parsed_sys
                dia_bp = dia_bp if dia_bp is not None else parsed_dia
            except ValueError:
                raise
            except Exception:
                raise ValueError("Blood pressure must be in 'systolic/diastolic' format (e.g. 120/80).")
        if sys_bp is not None and dia_bp is not None and sys_bp <= dia_bp:
            raise ValueError("Systolic BP must be greater than Diastolic BP.")
        return self

class HealthRecordReviewUpdate(BaseModel):
    review_status: str
    doctor_notes: Optional[str] = None

class HealthRecordCreate(HealthRecordBase):
    pass

class HealthRecord(HealthRecordBase, MongoBaseModel):
    recorded_by: str
    recorded_at: datetime


# Prediction Factors
class PredictionFactorBase(BaseModel):
    feature_name: str
    feature_value: str
    importance: Decimal
    direction: int

class PredictionFactor(PredictionFactorBase, MongoBaseModel):
    prediction_id: str


# Prediction Schemas
class PredictionBase(BaseModel):
    patient_id: str
    health_record_id: str
    model_name: str
    disease: str
    probability: Decimal
    risk_level: str
    prediction_result: Optional[str] = None
    model_version: str

    model_config = {
        "protected_namespaces": ()
    }

class PredictionCreate(PredictionBase):
    pass

class Prediction(PredictionBase, MongoBaseModel):
    predicted_at: datetime
    factors: List[PredictionFactor] = []


# Alert Schemas
class AlertBase(BaseModel):
    patient_id: str
    prediction_id: Optional[str] = None
    alert_type: str
    recipient_type: str
    message: str
    channel: Optional[str] = 'DASHBOARD'
    status: Optional[str] = 'UNREAD'

class Alert(AlertBase, MongoBaseModel):
    created_at: datetime
    sent_at: Optional[datetime] = None


# Followup Schemas
class FollowupBase(BaseModel):
    patient_id: str
    patient_name: Optional[str] = None
    patient_code: Optional[str] = None
    followup_date: date
    notes: Optional[str] = None
    status: Optional[str] = 'PENDING'
    priority: Optional[str] = 'MEDIUM'
    reason: Optional[str] = None
    village_name: Optional[str] = None
    subdistrict_name: Optional[str] = None
    doctor_name: Optional[str] = None

class FollowupCreate(FollowupBase):
    pass

class FollowupUpdate(BaseModel):
    followup_date: Optional[date] = None
    notes: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    reason: Optional[str] = None

class Followup(FollowupBase, MongoBaseModel):
    doctor_id: str
    nurse_id: Optional[str] = None
    clinic_id: Optional[str] = None
    area_id: Optional[str] = None
    village_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None
    idempotency_key: Optional[str] = None
    patient: Optional[Patient] = None


# Audit Log Schemas
class AuditLogBase(BaseModel):
    user_id: str
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    details: Optional[str] = None

class AuditLog(AuditLogBase, MongoBaseModel):
    timestamp: datetime


# Clinical Support Schemas
class ClinicalRecommendationBase(BaseModel):
    patient_id: str
    health_record_id: str
    prediction_ids: List[str]
    condition_results: List[dict]
    overall_priority: str
    clinical_attention: List[str]
    patient_safe_summary: str
    followup_priority: Optional[str] = None
    status: str = 'PENDING_REVIEW'

class ClinicalRecommendationCreate(ClinicalRecommendationBase):
    pass

class ClinicalRecommendation(ClinicalRecommendationBase, MongoBaseModel):
    generated_at: datetime
    reviewed_at: Optional[datetime] = None
    reviewed_by: Optional[str] = None
    doctor_notes: Optional[str] = None

class DoctorReviewBase(BaseModel):
    patient_id: str
    recommendation_id: str
    decision: str
    doctor_notes: Optional[str] = None
    previous_status: str
    new_status: str

class DoctorReviewCreate(DoctorReviewBase):
    pass

class DoctorReview(DoctorReviewBase, MongoBaseModel):
    doctor_id: str
    reviewed_at: datetime
    created_at: datetime

# FieldVisit Schemas (New)
class FieldVisitBase(BaseModel):
    nurse_id: Optional[str] = None
    patient_id: str
    clinic_id: Optional[str] = None
    area_id: Optional[str] = None
    village_id: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    accuracy: Optional[float] = None
    visit_type: Optional[str] = 'REGULAR'
    notes: Optional[str] = None
    status: Optional[str] = 'STARTED'
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    idempotency_key: Optional[str] = None

class FieldVisitCreate(FieldVisitBase):
    pass

class FieldVisit(FieldVisitBase, MongoBaseModel):
    created_at: datetime

# Notification Schema
class Notification(BaseModel):
    id: Optional[str] = None
    recipient_id: str
    type: str
    title: str
    message: str
    priority: str = "MEDIUM"
    is_read: bool = False
    created_at: datetime = Field(default_factory=datetime.utcnow)
    patient_id: Optional[str] = None
    health_record_id: Optional[str] = None
    followup_id: Optional[str] = None
    link: Optional[str] = None


# Push Notification Schemas
class PushSubscriptionKeys(BaseModel):
    p256dh: str
    auth: str

class PushSubscriptionCreate(BaseModel):
    endpoint: str
    keys: PushSubscriptionKeys
    user_agent: Optional[str] = None

class VapidPublicKeyResponse(BaseModel):
    public_key: str

# Vitals Reminder Schema
class VitalsReminder(BaseModel):
    patient_id: str
    patient_name: str
    patient_code: str
    village_id: Optional[str] = None
    village_name: Optional[str] = None
    last_recorded_at: Optional[datetime] = None
    reminder_reason: str
    reminder_status: str  # 'Entry Needed' | 'Due for Review' | 'Recorded'
    followup_id: Optional[str] = None
    scheduled_date: Optional[datetime] = None
    priority: Optional[str] = None


