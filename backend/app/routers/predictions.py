from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.database import Database
from typing import List
from bson import ObjectId
import datetime

from ..database import get_db
from ..schemas import Prediction as PredictionSchema, Patient, HealthRecord, User
from .auth import get_current_user
from .patients import enforce_patient_area_access, find_by_id, _id_variants
from ..ml.predictor import predict_risk
from ..ml.model_registry import ModelNotConfiguredException, get_model_metrics
from ..services.audit import log_audit

router = APIRouter(prefix="/predictions", tags=["Predictions"])


def serialize_doc(doc):
    if doc and "_id" in doc:
        doc["id"] = str(doc["_id"])
    return doc


def _attach_factors(db: Database, pred: dict) -> dict:
    pred = serialize_doc(pred)
    pred_id = pred.get("id") or str(pred.get("_id", ""))
    if pred_id and not pred.get("factors"):
        factors = list(db.prediction_factors.find({"prediction_id": pred_id}))
        for f in factors:
            f["id"] = str(f["_id"])
        pred["factors"] = factors
    return pred


@router.post("/{patient_id}", response_model=PredictionSchema, status_code=status.HTTP_201_CREATED)
def trigger_prediction(
    patient_id: str,
    model_name: str,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    patient_doc = find_by_id(db.patients, patient_id)
    if not patient_doc:
        raise HTTPException(status_code=404, detail="Patient not found")

    enforce_patient_area_access(current_user, patient_doc, db)

    latest_record_doc = db.health_records.find_one(
        {"patient_id": {"$in": _id_variants(patient_doc["_id"])}},
        sort=[("recorded_at", -1)]
    )

    if not latest_record_doc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No health records found for this patient. Please enter health measurements first."
        )

    p_dict = dict(patient_doc)
    p_dict["id"] = str(p_dict["_id"])
    try:
        patient_obj = Patient(**p_dict)
    except Exception:
        patient_obj = Patient.construct(**p_dict)

    h_dict = dict(latest_record_doc)
    h_dict["id"] = str(h_dict["_id"])
    h_dict.setdefault("recorded_at", datetime.datetime.utcnow())
    h_dict.setdefault("recorded_by", "sys")
    try:
        record_obj = HealthRecord(**h_dict)
    except Exception:
        record_obj = HealthRecord.construct(**h_dict)

    try:
        prediction = predict_risk(db, record_obj, patient_obj, model_name)
        if "_id" not in prediction and "id" not in prediction:
            result = db.predictions.insert_one(prediction)
            prediction["_id"] = result.inserted_id
            prediction_id = str(result.inserted_id)
        else:
            prediction_id = str(prediction.get("_id", prediction.get("id")))

        log_audit(
            db,
            str(current_user.id) if hasattr(current_user, 'id') else str(current_user.get("id", "sys")),
            "TRIGGER_PREDICTION",
            "predictions",
            prediction_id,
            f"Triggered {model_name} prediction. Risk={prediction.get('risk_level')} Prob={float(prediction.get('probability', 0)):.2f}"
        )
        return _attach_factors(db, prediction)

    except ModelNotConfiguredException as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.get("/patient/{patient_id}", response_model=List[PredictionSchema])
def get_patient_predictions(
    patient_id: str,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    patient = find_by_id(db.patients, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    enforce_patient_area_access(current_user, patient, db)

    predictions = list(
        db.predictions.find({"patient_id": {"$in": _id_variants(patient["_id"])}}).sort("predicted_at", -1)
    )
    return [_attach_factors(db, p) for p in predictions]


@router.get("/metrics", status_code=status.HTTP_200_OK)
def get_model_evaluation_metrics(
    current_user: User = Depends(get_current_user)
):
    metrics = get_model_metrics()
    if not metrics:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation metrics are not available. Ensure ML training has run successfully."
        )
    return metrics


@router.get("/{prediction_id}", response_model=PredictionSchema)
def get_prediction_detail(
    prediction_id: str,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    if not ObjectId.is_valid(prediction_id):
        raise HTTPException(status_code=400, detail="Invalid prediction ID")

    prediction = db.predictions.find_one({"_id": ObjectId(prediction_id)})
    if not prediction:
        raise HTTPException(status_code=404, detail="Prediction record not found")

    patient = find_by_id(db.patients, prediction.get("patient_id"))
    if patient:
        enforce_patient_area_access(current_user, patient, db)
    return _attach_factors(db, prediction)
