from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database
from typing import List, Optional
from bson import ObjectId

from ..database import get_db
from ..schemas import Alert as AlertSchema, User
from .auth import get_current_user
from .patients import enforce_patient_area_access, find_by_id, build_doctor_patient_filter, _id_variants

router = APIRouter(prefix="/alerts", tags=["Alerts"])


def serialize_doc(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
    return doc


@router.get("", response_model=List[AlertSchema])
def get_alerts(
    status_param: Optional[str] = None,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    filter_query = {}
    role = current_user.get("role")

    if role == 'PATIENT':
        pid = current_user.get("patient_id")
        if not pid:
            return []
        filter_query["patient_id"] = {"$in": _id_variants(pid)}
        filter_query["recipient_type"] = 'PATIENT'
    elif role == 'NURSE':
        if current_user.get("area_id"):
            p_query = {"area_id": {"$in": _id_variants(current_user.get("area_id"))}}
        elif current_user.get("village_id"):
            p_query = {"village_id": {"$in": _id_variants(current_user.get("village_id"))}}
        else:
            return []
        patients_in_area = list(db.patients.find(p_query, {"_id": 1}))
        p_ids = []
        for p in patients_in_area:
            p_ids.extend(_id_variants(p["_id"]))
        filter_query["patient_id"] = {"$in": p_ids}
        filter_query["recipient_type"] = {"$in": ['NURSE', 'PATIENT']}
    elif role == 'DOCTOR':
        doc_filter = build_doctor_patient_filter(current_user, db)
        patients_in_area = list(db.patients.find(doc_filter or {}, {"_id": 1}))
        p_ids = []
        for p in patients_in_area:
            p_ids.extend(_id_variants(p["_id"]))
        filter_query["patient_id"] = {"$in": p_ids}
        filter_query["recipient_type"] = 'DOCTOR'

    if status_param:
        filter_query["status"] = status_param.upper()

    alerts = list(db.alerts.find(filter_query).sort("_id", -1))
    return [serialize_doc(a) for a in alerts]


@router.patch("/{alert_id}/read", response_model=AlertSchema)
def mark_alert_read(
    alert_id: str,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not ObjectId.is_valid(alert_id):
        raise HTTPException(status_code=400, detail="Invalid alert ID")
    alert = db.alerts.find_one({"_id": ObjectId(alert_id)})
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    patient = find_by_id(db.patients, alert["patient_id"]) if alert.get("patient_id") else None
    if patient:
        enforce_patient_area_access(current_user, patient, db)

    db.alerts.update_one({"_id": ObjectId(alert_id)}, {"$set": {"status": "READ"}})
    alert["status"] = "READ"
    return serialize_doc(alert)
