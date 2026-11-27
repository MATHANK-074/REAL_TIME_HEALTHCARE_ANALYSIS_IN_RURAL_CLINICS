from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from typing import List
from decimal import Decimal
from bson import ObjectId
import datetime
import traceback

from ..database import get_db
from ..schemas import HealthRecord as HealthRecordSchema, HealthRecordCreate, HealthRecordReviewUpdate, VitalsReminder, User
from .auth import get_current_user, require_role
from .patients import enforce_patient_area_access, find_by_id, build_doctor_patient_filter, _id_variants
from ..services.audit import log_audit

router = APIRouter(prefix="/health-records", tags=["Health Records"])


def serialize_doc(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
    return doc


@router.post("", response_model=HealthRecordSchema, status_code=status.HTTP_201_CREATED)
def create_health_record(
    record_data: HealthRecordCreate,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if current_user.get("role") not in ['NURSE', 'ADMIN']:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Nurses and Admins can log health records"
        )

    patient = find_by_id(db.patients, record_data.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    enforce_patient_area_access(current_user, patient, db)

    if getattr(record_data, "idempotency_key", None):
        existing_record = db.health_records.find_one({"idempotency_key": record_data.idempotency_key})
        if existing_record:
            return serialize_doc(existing_record)

    bmi = record_data.bmi
    if record_data.weight and record_data.height:
        h = float(record_data.height)
        w = float(record_data.weight)
        if h > 0:
            if h > 3.0:
                h = h / 100.0
            bmi = float(Decimal(w / (h * h)))

    db_record = record_data.dict()
    if db_record.get("weight") is not None:
        db_record["weight"] = float(db_record["weight"])
    if db_record.get("height") is not None:
        db_record["height"] = float(db_record["height"])
    if db_record.get("temperature") is not None:
        db_record["temperature"] = float(db_record["temperature"])
    if db_record.get("blood_sugar_fasting") is not None:
        db_record["blood_sugar_fasting"] = float(db_record["blood_sugar_fasting"])
    if db_record.get("blood_sugar_random") is not None:
        db_record["blood_sugar_random"] = float(db_record["blood_sugar_random"])
    db_record["bmi"] = float(bmi) if bmi else None

    bp = db_record.get("blood_pressure")
    if bp and "/" in bp:
        try:
            sys_val, dia_val = bp.split("/")
            db_record["systolic_bp"] = int(sys_val.strip())
            db_record["diastolic_bp"] = int(dia_val.strip())
        except Exception:
            pass

    if db_record.get("blood_sugar_fasting"):
        db_record["blood_glucose"] = int(float(db_record["blood_sugar_fasting"]))
    elif db_record.get("blood_sugar_random"):
        db_record["blood_glucose"] = int(float(db_record["blood_sugar_random"]))

    now_utc = datetime.datetime.utcnow()
    db_record["patient_id"] = str(patient["_id"])
    db_record["recorded_by"] = str(current_user.id) if hasattr(current_user, 'id') else str(current_user.get("id", "sys"))
    db_record["recorded_at"] = getattr(record_data, "recorded_at", None) or now_utc
    db_record["created_at"] = now_utc
    if getattr(record_data, "idempotency_key", None):
        db_record["idempotency_key"] = record_data.idempotency_key
        db_record["synced_at"] = now_utc
    else:
        db_record.pop("idempotency_key", None)
    db_record["review_status"] = "PENDING_REVIEW"
    db_record["reviewed_by"] = None
    db_record["reviewed_at"] = None
    db_record["doctor_notes"] = None

    result = db.health_records.insert_one(db_record)
    db_record["_id"] = result.inserted_id

    log_audit(db, db_record["recorded_by"], "CREATE_HEALTH_RECORD", "health_records", str(db_record["_id"]), f"Created health record for patient {patient.get('name')} ({patient.get('patient_code')})")

    # Step 1: Run Clinical Support Engine (Triggers predictions + recommendation)
    try:
        from ..services.clinical_support_service import generate_recommendation
        generate_recommendation(db, db_record, patient)
    except Exception as e:
        print(f"[REC_ERROR] Failed to generate recommendation: {e}")
        traceback.print_exc()

    # Step 2: Notify assigned doctor(s)
    try:
        from ..services.notification_service import notify_health_review_required
        notify_health_review_required(db, db_record, patient)
    except Exception as e:
        print(f"[NOTIF_ERROR] Failed to send notification: {e}")
        traceback.print_exc()

    return serialize_doc(db_record)


@router.get("/patient/{patient_id}", response_model=List[HealthRecordSchema])
def get_patient_health_records(
    patient_id: str,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    patient = find_by_id(db.patients, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    enforce_patient_area_access(current_user, patient, db)

    records = list(
        db.health_records.find({"patient_id": {"$in": _id_variants(patient["_id"])}}).sort("recorded_at", -1)
    )
    return [serialize_doc(r) for r in records]


@router.get("/pending-review", response_model=List[HealthRecordSchema])
def get_pending_reviews(
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["DOCTOR", "ADMIN"]))
):
    """Retrieve all health records pending review for the Doctor's assigned location."""
    filter_query = {"review_status": "PENDING_REVIEW"}

    if current_user.get("role") == 'DOCTOR':
        doc_filter = build_doctor_patient_filter(current_user, db)
        if not doc_filter:
            return []
        patients = list(db.patients.find(doc_filter, {"_id": 1}))
        p_ids = []
        for p in patients:
            p_ids.extend(_id_variants(p["_id"]))
        filter_query["patient_id"] = {"$in": p_ids}

    records = list(db.health_records.find(filter_query).sort("recorded_at", -1))
    return [serialize_doc(r) for r in records]


@router.patch("/{record_id}/review", response_model=HealthRecordSchema)
def review_health_record(
    record_id: str,
    review_data: HealthRecordReviewUpdate,
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["DOCTOR", "ADMIN"]))
):
    if not ObjectId.is_valid(record_id):
        raise HTTPException(status_code=400, detail="Invalid health record ID")
    record = db.health_records.find_one({"_id": ObjectId(record_id)})
    if not record:
        raise HTTPException(status_code=404, detail="Health record not found")

    patient = find_by_id(db.patients, record.get("patient_id"))
    if patient:
        enforce_patient_area_access(current_user, patient, db)

    update_fields = {
        "review_status": review_data.review_status.upper(),
        "doctor_notes": review_data.doctor_notes,
        "reviewed_by": str(current_user.id) if hasattr(current_user, 'id') else str(current_user.get("id", "sys")),
        "reviewed_at": datetime.datetime.utcnow()
    }

    db.health_records.update_one({"_id": ObjectId(record_id)}, {"$set": update_fields})

    if patient:
        from ..services.notification_service import notify_patient_review_completed
        notify_patient_review_completed(
            db,
            patient,
            decision=update_fields["review_status"],
            doctor_notes=review_data.doctor_notes,
            health_record_id=record_id,
        )

    log_audit(db, update_fields["reviewed_by"], "REVIEW_HEALTH_RECORD", "health_records", record_id, f"Reviewed record status={update_fields['review_status']} for patient {patient.get('name') if patient else 'Unknown'}")

    record.update(update_fields)
    return serialize_doc(record)


@router.get("/reminders", response_model=List[VitalsReminder])
def get_vitals_reminders(
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["NURSE", "ADMIN"]))
):
    filter_query = {}
    if current_user.get("role") == 'NURSE':
        user_area = current_user.get("area_id")
        user_village = current_user.get("village_id")
        if user_area:
            filter_query["area_id"] = {"$in": _id_variants(user_area)}
        elif user_village:
            filter_query["village_id"] = {"$in": _id_variants(user_village)}

    patients = list(db.patients.find(filter_query).sort("_id", -1))
    villages = {str(v["_id"]): v.get("name") for v in db.villages.find()}

    today = datetime.datetime.now()
    today_start = datetime.datetime(today.year, today.month, today.day)

    reminders = []
    vitals_keywords = ['vital', 'bp', 'glucose', 'sugar', 'hypertension', 're-assessment', 'screening', 'check', 'review']

    for p in patients:
        pid_str = str(p["_id"])
        pid_query = _id_variants(pid_str)

        hrs = list(db.health_records.find({"patient_id": {"$in": pid_query}}).sort("recorded_at", -1).limit(1))
        latest_hr = hrs[0] if hrs else None
        last_recorded_at = latest_hr.get("recorded_at") if latest_hr else None

        fus = list(db.followups.find({
            "patient_id": {"$in": pid_query},
            "status": {"$in": ["PENDING", "SCHEDULED"]}
        }).sort("followup_date", 1))

        reminder_reason = None
        reminder_status = None
        followup_id = None
        scheduled_date = None
        fu_priority = None

        if not latest_hr:
            reminder_status = "Entry Needed"
            reminder_reason = "Initial vitals registration required"
            if fus:
                fu = fus[0]
                followup_id = str(fu["_id"])
                scheduled_date = fu.get("followup_date")
                fu_priority = fu.get("priority")
                if fu.get("reason"):
                    reminder_reason = f"Initial vitals needed & follow-up: {fu.get('reason')}"
        else:
            vitals_fu = None
            for f in fus:
                combined_text = f"{f.get('reason', '') or ''} {f.get('notes', '') or ''}".lower()
                if any(k in combined_text for k in vitals_keywords) or f.get("priority") in ["HIGH", "URGENT", "CRITICAL"]:
                    vitals_fu = f
                    break
            if not vitals_fu and fus:
                vitals_fu = fus[0]

            if vitals_fu:
                followup_id = str(vitals_fu["_id"])
                scheduled_date = vitals_fu.get("followup_date")
                fu_priority = vitals_fu.get("priority")
                reminder_status = "Due for Review"

                f_date = vitals_fu.get("followup_date")
                is_due_or_past = False
                if f_date:
                    f_dt = datetime.datetime(f_date.year, f_date.month, f_date.day) if isinstance(f_date, datetime.date) and not isinstance(f_date, datetime.datetime) else f_date
                    is_due_or_past = (f_dt <= today_start)

                fu_title = vitals_fu.get("reason") or vitals_fu.get("notes") or "Clinical Vitals Review"
                if is_due_or_past:
                    reminder_reason = f"Doctor scheduled review due: {fu_title}"
                else:
                    reminder_reason = f"Upcoming scheduled review: {fu_title}"
            else:
                reminder_status = "Recorded"
                reminder_reason = "Vitals recorded; routine monitoring up to date"

        vil_id_str = str(p.get("village_id") or "")
        vil_name = villages.get(vil_id_str, p.get("village_name", ""))

        reminders.append(VitalsReminder(
            patient_id=pid_str,
            patient_name=p.get("name", "Unknown Patient"),
            patient_code=p.get("patient_code", f"RH-{pid_str[-4:]}"),
            village_id=vil_id_str or None,
            village_name=vil_name or None,
            last_recorded_at=last_recorded_at,
            reminder_reason=reminder_reason,
            reminder_status=reminder_status,
            followup_id=followup_id,
            scheduled_date=scheduled_date,
            priority=fu_priority
        ))

    return reminders
