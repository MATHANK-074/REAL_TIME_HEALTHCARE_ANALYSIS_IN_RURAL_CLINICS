from fastapi import APIRouter, Depends, HTTPException
from pymongo.database import Database
from typing import List, Optional
from bson import ObjectId
from pydantic import BaseModel
import datetime

from ..database import get_db
from ..schemas import User
from .auth import require_role
from .patients import enforce_patient_area_access, find_by_id, build_doctor_patient_filter, _id_variants
from ..services.clinical_support_service import submit_doctor_decision

router = APIRouter(prefix="/reviews", tags=["Clinical Reviews"])


def serialize_doc(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
        del doc["_id"]
    return doc


@router.get("/queue", response_model=List[dict])
def get_clinical_review_queue(
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["DOCTOR", "ADMIN"]))
):
    """
    Retrieve the prioritized clinical review queue for the Doctor.
    Strictly filters by the Doctor's assigned facility/clinic or subdistrict.
    """
    if current_user.get("role") == 'DOCTOR':
        if not current_user.get("clinic_id") and not current_user.get("subdistrict_id"):
            return []

    p_ids = []
    if current_user.get("role") == 'DOCTOR':
        doc_filter = build_doctor_patient_filter(current_user, db)
        patients = list(db.patients.find(doc_filter or {}, {"_id": 1}))
        for p in patients:
            p_ids.extend(_id_variants(p["_id"]))
        if not p_ids:
            return []

    pipeline = []
    if current_user.get("role") == 'DOCTOR':
        pipeline.append({"$match": {"patient_id": {"$in": p_ids}}})

    pipeline.extend([
        {"$sort": {"generated_at": -1, "created_at": -1, "_id": -1}},
        {"$group": {
            "_id": "$patient_id",
            "latest_rec": {"$first": "$$ROOT"}
        }},
        {"$replaceRoot": {"newRoot": "$latest_rec"}},
        {"$match": {"status": "PENDING_REVIEW"}}
    ])

    recs = list(db.clinical_recommendations.aggregate(pipeline))

    queue = []
    for r in recs:
        p = find_by_id(db.patients, r.get("patient_id"))
        if not p:
            continue

        gen_at = r.get("generated_at") or r.get("created_at")
        if not gen_at and "_id" in r:
            try:
                if isinstance(r["_id"], ObjectId):
                    gen_at = r["_id"].generation_time.isoformat()
                elif ObjectId.is_valid(str(r["_id"])):
                    gen_at = ObjectId(str(r["_id"])).generation_time.isoformat()
            except Exception:
                pass
        if hasattr(gen_at, "isoformat"):
            gen_at = gen_at.isoformat()
        if not gen_at:
            gen_at = datetime.datetime.utcnow().isoformat()

        cleaned_conditions = []
        for cond in r.get("condition_results", []):
            cond_copy = dict(cond)
            if isinstance(cond_copy.get("factors"), list):
                cond_copy["factors"] = [
                    {k: (str(v) if isinstance(v, ObjectId) else v) for k, v in f.items() if k != "_id"}
                    for f in cond_copy["factors"]
                ]
            cleaned_conditions.append(cond_copy)

        queue.append({
            "id": str(r["_id"]),
            "patient_id": str(p["_id"]),
            "patient_name": p.get("name"),
            "patient_code": p.get("patient_code"),
            "age": p.get("age"),
            "gender": p.get("gender"),
            "overall_priority": r.get("overall_priority"),
            "status": r.get("status"),
            "generated_at": gen_at,
            "condition_results": cleaned_conditions
        })

    priority_scores = {"URGENT": 4, "HIGH": 3, "MODERATE": 2, "MEDIUM": 2, "LOW": 1}
    queue.sort(key=lambda x: (priority_scores.get(x["overall_priority"], 0), str(x["generated_at"])), reverse=True)

    return queue


@router.get("/{patient_id}", response_model=dict)
def get_patient_clinical_review(
    patient_id: str,
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["DOCTOR", "ADMIN"]))
):
    """Get the comprehensive review data for a specific patient."""
    patient = find_by_id(db.patients, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    enforce_patient_area_access(current_user, patient, db)

    pid_variants = _id_variants(patient["_id"])
    rec = db.clinical_recommendations.find_one(
        {"patient_id": {"$in": pid_variants}},
        sort=[("generated_at", -1), ("_id", -1)]
    )

    if not rec:
        raise HTTPException(status_code=404, detail="No clinical recommendations found for this patient.")

    # Populate or sanitize factors so no raw ObjectId remains
    for cond in rec.get("condition_results", []):
        if not cond.get("factors") and cond.get("prediction_id"):
            factors = list(db.prediction_factors.find({"prediction_id": str(cond["prediction_id"])}, {"_id": 0}))
            cond["factors"] = factors
        elif isinstance(cond.get("factors"), list):
            cond["factors"] = [
                {k: (str(v) if isinstance(v, ObjectId) else v) for k, v in f.items() if k != "_id"}
                for f in cond["factors"]
            ]

    record = None
    if rec.get("health_record_id"):
        record = find_by_id(db.health_records, rec["health_record_id"])
    if not record:
        record = db.health_records.find_one({"patient_id": {"$in": pid_variants}}, sort=[("recorded_at", -1)])

    return {
        "patient": serialize_doc(patient),
        "health_record": serialize_doc(record),
        "recommendation": serialize_doc(rec)
    }


class DecisionUpdate(BaseModel):
    decision: str
    doctor_notes: Optional[str] = None


@router.post("/{recommendation_id}/decision", response_model=dict)
def submit_review_decision(
    recommendation_id: str,
    payload: DecisionUpdate,
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["DOCTOR"]))
):
    """Submit a doctor's decision (APPROVE, MODIFY, DISMISS) with notes."""
    if payload.decision.upper() not in ["APPROVE", "MODIFY", "DISMISS"]:
        raise HTTPException(status_code=400, detail="Invalid decision.")

    if payload.decision.upper() in ["MODIFY", "DISMISS"] and not payload.doctor_notes:
        raise HTTPException(status_code=400, detail="Doctor notes are required when modifying or dismissing.")

    if not ObjectId.is_valid(recommendation_id):
        raise HTTPException(status_code=400, detail="Invalid recommendation ID")

    rec = db.clinical_recommendations.find_one({"_id": ObjectId(recommendation_id)})
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found")

    if rec.get("status") in ["APPROVE", "MODIFY", "DISMISS"]:
        raise HTTPException(status_code=400, detail="This assessment has already been reviewed.")

    patient = find_by_id(db.patients, rec["patient_id"])
    if patient:
        enforce_patient_area_access(current_user, patient, db)

    doctor_id = str(current_user.id) if hasattr(current_user, 'id') else str(current_user.get("id"))
    review = submit_doctor_decision(db, recommendation_id, doctor_id, payload.decision, payload.doctor_notes)

    return serialize_doc(review)
