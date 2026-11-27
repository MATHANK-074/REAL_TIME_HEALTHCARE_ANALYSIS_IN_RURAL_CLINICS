from bson import ObjectId
import datetime
from pymongo.database import Database

from ..ml.predictor import predict_risk
from ..schemas import Patient, HealthRecord as HealthRecordSchema

# Active ML models supported by the registry
SUPPORTED_MODELS = [
    "diabetes",
    "hypertension",
    "maternal",
]


def generate_recommendation(db: Database, health_record: dict, patient: dict) -> dict:
    """
    Runs all applicable active AI models (Diabetes, Hypertension, Maternal for female patients)
    for a given health record, stores the predictions, and generates a unified rule-based
    Clinical Recommendation.
    """
    p_dict = dict(patient)
    if "_id" in p_dict and "id" not in p_dict:
        p_dict["id"] = str(p_dict["_id"])

    h_dict = dict(health_record)
    if "_id" in h_dict and "id" not in h_dict:
        h_dict["id"] = str(h_dict["_id"])
    if "recorded_at" not in h_dict or h_dict["recorded_at"] is None:
        h_dict["recorded_at"] = datetime.datetime.utcnow()
    if "recorded_by" not in h_dict or h_dict["recorded_by"] is None:
        h_dict["recorded_by"] = "sys"

    patient_id = str(p_dict["id"])
    record_id = str(h_dict["id"])

    condition_results = []

    try:
        patient_obj = Patient(**p_dict)
    except Exception:
        patient_obj = Patient.construct(**p_dict)

    try:
        record_obj = HealthRecordSchema(**h_dict)
    except Exception:
        record_obj = HealthRecordSchema.construct(**h_dict)

    print(f"[NURSE_ASSESSMENT] patient_id={patient_id} record_id={record_id} name={patient.get('name')}")

    patient_gender = str(getattr(patient_obj, "gender", "") or p_dict.get("gender", "")).strip().lower()

    for model_name in SUPPORTED_MODELS:
        # Maternal model only applies to female patients
        if model_name == "maternal" and patient_gender != "female":
            continue

        try:
            prediction = predict_risk(db, record_obj, patient_obj, model_name)

            if "_id" not in prediction and "id" not in prediction:
                result = db.predictions.insert_one(prediction)
                prediction["_id"] = result.inserted_id

            pred_id_str = str(prediction.get("_id", prediction.get("id")))
            prob_val = float(prediction.get("probability", 0))
            risk_val = prediction.get("risk_level")

            # Use factors returned by predict_risk, or fetch from prediction_factors if missing
            factors = prediction.get("factors")
            if factors is None:
                factors = list(db.prediction_factors.find({"prediction_id": pred_id_str}, {"_id": 0}))
            else:
                factors = [{k: v for k, v in f.items() if k != "_id"} for f in factors]

            print(f"[PREDICTION] record_id={record_id} model={model_name} risk={risk_val} prob={prob_val:.4f} pred_id={pred_id_str}")

            condition_results.append({
                "model_name": prediction.get("model_name"),
                "disease": prediction.get("disease"),
                "risk_level": risk_val,
                "probability": prob_val,
                "prediction_id": pred_id_str,
                "factors": factors
            })
        except Exception as e:
            print(f"[PREDICTION] record_id={record_id} model={model_name} status=failure error={str(e)}")
            condition_results.append({
                "model_name": model_name.upper(),
                "disease": model_name.capitalize(),
                "risk_level": "UNAVAILABLE",
                "probability": None,
                "factors": [],
                "error": str(e)
            })

    # Rule-Based Risk Aggregation (Map MEDIUM -> MODERATE for queue consistency)
    overall_priority = "LOW"
    clinical_attention = []

    priority_scores = {
        "URGENT": 4,
        "HIGH": 3,
        "MODERATE": 2,
        "MEDIUM": 2,
        "LOW": 1,
        "UNAVAILABLE": 0,
    }
    score_to_priority = {4: "URGENT", 3: "HIGH", 2: "MODERATE", 1: "LOW"}

    highest_score = 0
    unavailable_count = 0

    for cond in condition_results:
        risk = str(cond.get("risk_level")).upper()
        if risk == "UNAVAILABLE":
            unavailable_count += 1
            clinical_attention.append(
                f"{cond.get('disease')} assessment was unavailable — "
                f"additional clinical/laboratory data required."
            )
            continue
        if risk in ["HIGH", "URGENT"]:
            clinical_attention.append(f"Elevated {cond.get('disease')} risk detected. Clinical review recommended.")
        elif risk in ["MEDIUM", "MODERATE"]:
            clinical_attention.append(f"Moderate {cond.get('disease')} risk detected. Monitor during clinical review.")

        score = priority_scores.get(risk, 0)
        if score > highest_score:
            highest_score = score

    if highest_score > 0:
        overall_priority = score_to_priority.get(highest_score, "LOW")
    elif unavailable_count == len(condition_results):
        overall_priority = "UNAVAILABLE"
        clinical_attention.append("Insufficient data to determine clinical priority. Additional assessment is required.")

    if not clinical_attention and overall_priority not in ["HIGH", "URGENT"]:
        clinical_attention.append("No elevated risks detected. Routine follow-up may be sufficient.")

    patient_safe_summary = (
        "Your latest health assessment has been reviewed by the AI system and sent to your doctor for final clinical review."
        if overall_priority in ["HIGH", "URGENT"] else
        "Your latest health assessment shows stable indicators. It has been sent to your doctor for routine review."
    )

    recommendation_doc = {
        "patient_id": patient_id,
        "health_record_id": record_id,
        "prediction_ids": [c["prediction_id"] for c in condition_results if "prediction_id" in c],
        "condition_results": condition_results,
        "overall_priority": overall_priority,
        "clinical_attention": clinical_attention,
        "patient_safe_summary": patient_safe_summary,
        "followup_priority": overall_priority if overall_priority != "UNAVAILABLE" else "MEDIUM",
        "status": "PENDING_REVIEW",
        "generated_at": datetime.datetime.utcnow(),
        "reviewed_at": None,
        "reviewed_by": None,
        "doctor_notes": None
    }

    res = db.clinical_recommendations.insert_one(recommendation_doc)
    recommendation_doc["_id"] = res.inserted_id

    return recommendation_doc


def submit_doctor_decision(db: Database, recommendation_id: str, doctor_id: str, decision: str, notes: str = None):
    """
    Records a Doctor's decision, creating an audit review record and updating the recommendation state.
    Does NOT modify the original ML predictions.
    """
    rec = db.clinical_recommendations.find_one({"_id": ObjectId(recommendation_id)})
    if not rec:
        raise ValueError("Clinical recommendation not found")

    previous_status = rec.get("status", "PENDING_REVIEW")
    new_status = decision.upper()

    now = datetime.datetime.utcnow()

    db.clinical_recommendations.update_one(
        {"_id": ObjectId(recommendation_id)},
        {"$set": {
            "status": new_status,
            "reviewed_at": now,
            "reviewed_by": doctor_id,
            "doctor_notes": notes
        }}
    )

    review_doc = {
        "patient_id": str(rec["patient_id"]),
        "recommendation_id": recommendation_id,
        "doctor_id": doctor_id,
        "decision": new_status,
        "doctor_notes": notes,
        "previous_status": previous_status,
        "new_status": new_status,
        "reviewed_at": now,
        "created_at": now
    }
    db.doctor_reviews.insert_one(review_doc)

    if rec.get("health_record_id"):
        try:
            hr_id = ObjectId(rec["health_record_id"])
        except Exception:
            hr_id = rec["health_record_id"]
        db.health_records.update_one(
            {"_id": hr_id},
            {"$set": {
                "review_status": new_status,
                "reviewed_by": doctor_id,
                "reviewed_at": now,
                "doctor_notes": notes
            }}
        )
        db.notifications.update_many(
            {
                "health_record_id": str(rec["health_record_id"]),
                "type": "HEALTH_REVIEW_REQUIRED",
                "is_read": False
            },
            {"$set": {"is_read": True}}
        )

    from .notification_service import notify_patient_review_completed, _find_by_id
    patient_doc = _find_by_id(db.patients, rec.get("patient_id"))
    if patient_doc:
        notify_patient_review_completed(
            db,
            patient_doc,
            decision=new_status,
            doctor_notes=notes,
            health_record_id=rec.get("health_record_id"),
        )

    return review_doc
