import datetime
from typing import Optional, List
from bson import ObjectId


def _id_variants(val) -> list:
    if not val:
        return []
    s = str(val)
    variants = [s]
    if ObjectId.is_valid(s):
        variants.append(ObjectId(s))
    return variants


def _find_by_id(collection, doc_id):
    if not doc_id:
        return None
    for v in _id_variants(doc_id):
        doc = collection.find_one({"_id": v})
        if doc:
            return doc
    return None


def create_notification(db, recipient_id: str, notif_type: str, title: str, message: str,
                        priority: str = "MEDIUM", patient_id: Optional[str] = None,
                        health_record_id: Optional[str] = None, followup_id: Optional[str] = None,
                        link: Optional[str] = None):
    """Insert a notification document into the `notifications` collection.
    Returns the inserted document (including generated _id)."""
    doc = {
        "recipient_id": str(recipient_id),
        "type": notif_type,
        "title": title,
        "message": message,
        "priority": priority,
        "is_read": False,
        "created_at": datetime.datetime.utcnow(),
        "patient_id": str(patient_id) if patient_id else None,
        "health_record_id": str(health_record_id) if health_record_id else None,
        "followup_id": str(followup_id) if followup_id else None,
        "link": link,
    }
    result = db.notifications.insert_one(doc)
    doc["_id"] = result.inserted_id
    return doc


def get_doctors_for_patient(db, patient) -> List[str]:
    """
    Resolve all active doctor user IDs responsible for a patient.
    Checks:
      1. Patient's clinic_id (clinic.doctor_id and doctors assigned to that clinic_id)
      2. Clinic's subdistrict_id or Patient's village_id/area_id -> village.subdistrict_id
         -> doctors assigned to that subdistrict_id.
    """
    doctor_ids: List[str] = []
    seen = set()

    def _add(uid):
        if uid:
            s = str(uid)
            if s not in seen:
                seen.add(s)
                doctor_ids.append(s)

    subdistrict_id = patient.get("subdistrict_id")
    clinic_id = patient.get("clinic_id")

    if clinic_id:
        clinic = _find_by_id(db.clinics, clinic_id)
        if clinic:
            if clinic.get("doctor_id"):
                _add(clinic["doctor_id"])
            if not subdistrict_id and clinic.get("subdistrict_id"):
                subdistrict_id = str(clinic["subdistrict_id"])

        for doc in db.users.find({
            "role": "DOCTOR",
            "clinic_id": {"$in": _id_variants(clinic_id)},
            "is_active": {"$ne": False}
        }):
            _add(doc["_id"])

    # Resolve village -> subdistrict fallback
    village_id = patient.get("village_id")
    if not village_id and patient.get("area_id"):
        area = _find_by_id(db.areas, patient.get("area_id"))
        if area and area.get("village_id"):
            village_id = str(area["village_id"])

    if not subdistrict_id and village_id:
        village = _find_by_id(db.villages, village_id)
        if village and village.get("subdistrict_id"):
            subdistrict_id = str(village["subdistrict_id"])

    if subdistrict_id:
        for doc in db.users.find({
            "role": "DOCTOR",
            "subdistrict_id": {"$in": _id_variants(subdistrict_id)},
            "is_active": {"$ne": False}
        }):
            _add(doc["_id"])

    return doctor_ids


def get_doctor_for_patient(db, patient):
    """Return the primary doctor user id responsible for the patient, or None."""
    doctors = get_doctors_for_patient(db, patient)
    return doctors[0] if doctors else None


def get_nurses_for_patient(db, patient) -> List[str]:
    """Return active nurse user IDs responsible for a patient using area_id or village_id."""
    nurse_ids: List[str] = []
    seen = set()

    def _add(uid):
        if uid:
            s = str(uid)
            if s not in seen:
                seen.add(s)
                nurse_ids.append(s)

    area_id = patient.get("area_id")
    if area_id:
        for nurse in db.users.find({
            "role": "NURSE",
            "area_id": {"$in": _id_variants(area_id)},
            "is_active": {"$ne": False}
        }):
            _add(nurse["_id"])

    village_id = patient.get("village_id")
    if not village_id and area_id:
        area = _find_by_id(db.areas, area_id)
        if area and area.get("village_id"):
            village_id = str(area["village_id"])

    if village_id:
        for nurse in db.users.find({
            "role": "NURSE",
            "village_id": {"$in": _id_variants(village_id)},
            "is_active": {"$ne": False}
        }):
            _add(nurse["_id"])

    return nurse_ids


def get_nurse_for_patient(db, patient):
    """Return the primary user id of the nurse responsible for the patient."""
    nurses = get_nurses_for_patient(db, patient)
    return nurses[0] if nurses else None


def notify_health_review_required(db, record, patient):
    doctor_ids = get_doctors_for_patient(db, patient)
    if not doctor_ids:
        return None
    title = "Health record requires review"
    message = f"New health record for patient {patient.get('name')} ({patient.get('patient_code', '')}) needs your review."
    link = f"/doctor/reviews/{patient.get('_id')}"
    created = []
    for doc_id in doctor_ids:
        created.append(create_notification(
            db, doc_id, "HEALTH_REVIEW_REQUIRED", title, message,
            priority="MEDIUM", patient_id=str(patient.get('_id')),
            health_record_id=str(record.get('_id')), link=link
        ))
    return created[0] if len(created) == 1 else created


def notify_followup_created(db, followup, patient):
    nurse_id = get_nurse_for_patient(db, patient)
    if not nurse_id:
        return None
    title = "New follow-up scheduled"
    message = f"Follow-up on {followup.get('followup_date')} for patient {patient.get('name')} has been created."
    link = f"/patients/{patient.get('_id')}"
    return create_notification(
        db, nurse_id, "FOLLOWUP_CREATED", title, message,
        priority=followup.get('priority', 'MEDIUM'),
        patient_id=str(patient.get('_id')),
        followup_id=str(followup.get('_id')), link=link
    )


def notify_followup_completed(db, followup, patient):
    doctor_ids = get_doctors_for_patient(db, patient)
    if not doctor_ids:
        return None
    title = "Follow-up completed"
    message = f"Follow-up scheduled for {followup.get('followup_date')} has been marked completed."
    link = f"/patients/{patient.get('_id')}"
    created = []
    for doc_id in doctor_ids:
        created.append(create_notification(
            db, doc_id, "FOLLOWUP_COMPLETED", title, message,
            priority=followup.get('priority', 'MEDIUM'),
            patient_id=str(patient.get('_id')),
            followup_id=str(followup.get('_id')), link=link
        ))
    return created[0] if len(created) == 1 else created


def notify_followup_missed(db, followup, patient):
    doctor_ids = get_doctors_for_patient(db, patient)
    if not doctor_ids:
        return None
    title = "Follow-up missed"
    message = f"Follow-up scheduled for {followup.get('followup_date')} was missed."
    link = f"/patients/{patient.get('_id')}"
    created = []
    for doc_id in doctor_ids:
        created.append(create_notification(
            db, doc_id, "FOLLOWUP_MISSED", title, message,
            priority="HIGH", patient_id=str(patient.get('_id')),
            followup_id=str(followup.get('_id')), link=link
        ))
    return created[0] if len(created) == 1 else created


def notify_needs_followup(db, record, patient):
    nurse_id = get_nurse_for_patient(db, patient)
    if not nurse_id:
        return None
    title = "Patient needs follow-up"
    message = f"Health record for patient {patient.get('name')} marked as Needs Follow-up."
    link = f"/patients/{patient.get('_id')}"
    return create_notification(
        db, nurse_id, "FOLLOWUP_CREATED", title, message,
        priority="HIGH", patient_id=str(patient.get('_id')),
        health_record_id=str(record.get('_id')), link=link
    )


def notify_escalated(db, record, patient, admin_user_id: str):
    doctor_ids = get_doctors_for_patient(db, patient)
    notifications = []
    title = "Health record escalated"
    message = f"Health record for patient {patient.get('name')} has been escalated."
    link = f"/doctor/reviews/{patient.get('_id')}"
    for doc_id in doctor_ids:
        notifications.append(create_notification(
            db, doc_id, "HEALTH_ESCALATED", title, message,
            priority="URGENT", patient_id=str(patient.get('_id')),
            health_record_id=str(record.get('_id')), link=link
        ))
    if admin_user_id:
        notifications.append(create_notification(
            db, admin_user_id, "HEALTH_ESCALATED", title, message,
            priority="URGENT", patient_id=str(patient.get('_id')),
            health_record_id=str(record.get('_id')), link=link
        ))
    return notifications


def notify_patient_followup_updated(db, followup, patient):
    """
    Sends a safe status update notification to the patient when their follow-up status changes.
    Does not expose sensitive clinical data.
    """
    patient_user = db.users.find_one({
        "role": "PATIENT",
        "patient_id": {"$in": _id_variants(patient.get("_id"))}
    })
    if not patient_user:
        return None

    status = str(followup.get("status", "")).upper()
    title = "Follow-up Status Updated"

    if status in ("SCHEDULED", "PENDING"):
        message = f"Your follow-up has been scheduled for {followup.get('followup_date')}. Please check your dashboard for details."
    elif status == "COMPLETED":
        message = f"Your follow-up scheduled on {followup.get('followup_date')} has been completed."
    else:
        message = "Your healthcare follow-up status has been updated."

    link = "/patient/followups"
    notif = create_notification(
        db, str(patient_user["_id"]), "FOLLOWUP_UPDATED", title, message,
        priority="LOW", patient_id=str(patient.get('_id')),
        followup_id=str(followup.get('_id')), link=link
    )

    from .push_notification_service import send_web_push
    send_web_push(db, str(patient_user["_id"]), title, message, link)

    return notif


def notify_patient_review_completed(db, patient, decision: str = "REVIEWED",
                                    doctor_notes: Optional[str] = None,
                                    health_record_id: Optional[str] = None):
    """Notify the linked patient account when a doctor completes a clinical review."""
    if not patient:
        return None

    patient_user = db.users.find_one({
        "role": "PATIENT",
        "patient_id": {"$in": _id_variants(patient.get("_id"))}
    })
    if not patient_user:
        return None

    title = "Doctor Clinical Review Updated"
    notes_preview = f" Doctor's note: {doctor_notes.strip()}" if doctor_notes and doctor_notes.strip() else ""
    message = (
        f"Your doctor has completed your health assessment review ({decision.upper()})."
        f"{notes_preview} Check your Patient Portal for details."
    )
    link = "/patient/history"

    notif = create_notification(
        db,
        str(patient_user["_id"]),
        "CLINICAL_REVIEW_COMPLETED",
        title,
        message,
        priority="MEDIUM",
        patient_id=str(patient.get("_id")),
        health_record_id=str(health_record_id) if health_record_id else None,
        link=link,
    )

    from .push_notification_service import send_web_push
    send_web_push(db, str(patient_user["_id"]), title, message, link)

    return notif
