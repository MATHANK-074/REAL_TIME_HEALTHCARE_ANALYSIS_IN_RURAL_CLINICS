from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from typing import List, Optional
from bson import ObjectId
import datetime

from ..database import get_db
from ..schemas import Followup as FollowupSchema, FollowupCreate, FollowupUpdate, User
from .auth import get_current_user, require_role
from .patients import enforce_patient_area_access, find_by_id, _id_variants
from ..services.notification_service import (
    notify_followup_created,
    notify_followup_completed,
    notify_followup_missed,
)
from ..services.audit import log_audit

router = APIRouter(prefix="/followups", tags=["Followups"])


def serialize_doc(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
    return doc


@router.post("", response_model=FollowupSchema, status_code=status.HTTP_201_CREATED)
def create_followup(
    followup_data: FollowupCreate,
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["DOCTOR", "ADMIN"]))
):
    patient = find_by_id(db.patients, followup_data.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    enforce_patient_area_access(current_user, patient, db)

    db_followup = followup_data.dict()
    if type(db_followup.get("followup_date")) is datetime.date:
        db_followup["followup_date"] = datetime.datetime.combine(db_followup["followup_date"], datetime.datetime.min.time())

    db_followup["doctor_id"] = str(current_user.get("id")) if current_user.get("role") == 'DOCTOR' else str(patient.get("doctor_id", "1"))
    db_followup["nurse_id"] = str(patient.get("nurse_id")) if patient.get("nurse_id") else None
    db_followup["clinic_id"] = str(patient.get("clinic_id")) if patient.get("clinic_id") else None
    db_followup["area_id"] = str(patient.get("area_id")) if patient.get("area_id") else None
    db_followup["village_id"] = str(patient.get("village_id")) if patient.get("village_id") else None

    db_followup["status"] = followup_data.status or 'PENDING'
    db_followup["priority"] = followup_data.priority or 'MEDIUM'

    db_followup["created_at"] = datetime.datetime.utcnow()
    db_followup["updated_at"] = datetime.datetime.utcnow()
    db_followup["completed_at"] = None

    result = db.followups.insert_one(db_followup)
    db_followup["_id"] = result.inserted_id

    notify_followup_created(db, db_followup, patient)

    from ..services.notification_service import notify_patient_followup_updated
    notify_patient_followup_updated(db, db_followup, patient)

    log_audit(db, str(current_user.id) if hasattr(current_user, 'id') else str(current_user.get("id", "sys")), "CREATE_FOLLOWUP", "followups", str(db_followup["_id"]), f"Scheduled followup for {patient.get('name')} on {db_followup['followup_date']}")

    return serialize_doc(db_followup)


@router.get("", response_model=List[FollowupSchema])
def get_followups(
    status_param: Optional[str] = None,
    patient_id: Optional[str] = None,
    priority: Optional[str] = None,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    filter_query = {}
    role = current_user.get("role")

    if role == 'NURSE':
        if current_user.get("area_id"):
            filter_query["area_id"] = {"$in": _id_variants(current_user.get("area_id"))}
        elif current_user.get("village_id"):
            filter_query["village_id"] = {"$in": _id_variants(current_user.get("village_id"))}

    elif role == 'DOCTOR':
        user_clinic = current_user.get("clinic_id")
        user_sub = current_user.get("subdistrict_id")
        if user_clinic and not user_sub:
            clinic_doc = find_by_id(db.clinics, user_clinic)
            if clinic_doc and clinic_doc.get("subdistrict_id"):
                user_sub = str(clinic_doc.get("subdistrict_id"))

        or_conds = []
        if user_clinic:
            or_conds.append({"clinic_id": {"$in": _id_variants(user_clinic)}})
        if user_sub:
            assigned_villages = list(db.villages.find({"subdistrict_id": {"$in": _id_variants(user_sub)}}))
            assigned_village_ids = []
            for v in assigned_villages:
                assigned_village_ids.extend(_id_variants(v["_id"]))
            if assigned_village_ids:
                or_conds.append({"village_id": {"$in": assigned_village_ids}})
        if or_conds:
            filter_query["$or"] = or_conds

    elif role == 'PATIENT':
        if not current_user.get("patient_id"):
            return []
        filter_query["patient_id"] = {"$in": _id_variants(current_user.get("patient_id"))}

    if status_param:
        filter_query["status"] = status_param.upper()

    if role != 'PATIENT' and patient_id:
        filter_query["patient_id"] = {"$in": _id_variants(patient_id)}

    if priority:
        filter_query["priority"] = priority.upper()

    followups = list(db.followups.find(filter_query).sort("followup_date", 1))

    subdistricts = {str(s["_id"]): s.get("name") for s in db.subdistricts.find()}
    villages = {str(v["_id"]): {"name": v.get("name"), "sub": subdistricts.get(str(v.get("subdistrict_id", "")))} for v in db.villages.find()}
    doctors = {str(u.get("id", u.get("_id"))): u.get("name") for u in db.users.find({"role": "DOCTOR"})}

    enriched_followups = []
    for f in followups:
        f_serialized = serialize_doc(f)
        vil_id = str(f.get("village_id") or "")
        p = find_by_id(db.patients, f_serialized.get("patient_id"))
        if p:
            f_serialized["patient_code"] = p.get("patient_code")
            f_serialized["patient_name"] = p.get("name")
            if not vil_id and p.get("village_id"):
                vil_id = str(p.get("village_id"))

        if vil_id in villages:
            f_serialized["village_name"] = villages[vil_id]["name"]
            f_serialized["subdistrict_name"] = villages[vil_id]["sub"]

        doc_id = str(f.get("doctor_id") or "")
        if doc_id in doctors:
            f_serialized["doctor_name"] = doctors[doc_id]

        enriched_followups.append(f_serialized)

    return enriched_followups


@router.put("/{followup_id}", response_model=FollowupSchema)
def update_followup(
    followup_id: str,
    followup_data: FollowupUpdate,
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["DOCTOR", "ADMIN", "NURSE"]))
):
    if not ObjectId.is_valid(followup_id):
        raise HTTPException(status_code=400, detail="Invalid followup ID")
    followup = db.followups.find_one({"_id": ObjectId(followup_id)})
    if not followup:
        raise HTTPException(status_code=404, detail="Followup not found")

    patient = find_by_id(db.patients, followup.get("patient_id"))
    if patient:
        enforce_patient_area_access(current_user, patient, db)

    update_fields = {"updated_at": datetime.datetime.utcnow()}
    if followup_data.status:
        update_fields["status"] = followup_data.status.upper()
        followup["status"] = followup_data.status.upper()
        if update_fields["status"] == "COMPLETED":
            update_fields["completed_at"] = datetime.datetime.utcnow()
            followup["completed_at"] = update_fields["completed_at"]

    if followup_data.notes is not None:
        update_fields["notes"] = followup_data.notes
        followup["notes"] = followup_data.notes
    if followup_data.followup_date:
        dt = followup_data.followup_date
        if type(dt) is datetime.date:
            dt = datetime.datetime.combine(dt, datetime.datetime.min.time())
        update_fields["followup_date"] = dt
        followup["followup_date"] = dt
    if followup_data.priority:
        update_fields["priority"] = followup_data.priority.upper()
        followup["priority"] = followup_data.priority.upper()
    if followup_data.reason is not None:
        update_fields["reason"] = followup_data.reason
        followup["reason"] = followup_data.reason

    db.followups.update_one({"_id": ObjectId(followup_id)}, {"$set": update_fields})
    if followup_data.status:
        new_status = followup_data.status.upper()
        if new_status == "COMPLETED" and patient:
            notify_followup_completed(db, followup, patient)
        elif new_status == "MISSED" and patient:
            notify_followup_missed(db, followup, patient)
    log_audit(db, str(current_user.id) if hasattr(current_user, 'id') else str(current_user.get("id", "sys")), "UPDATE_FOLLOWUP", "followups", followup_id, f"Updated followup status={followup.get('status')} for patient {patient.get('name') if patient else 'Unknown'}")
    return serialize_doc(followup)
