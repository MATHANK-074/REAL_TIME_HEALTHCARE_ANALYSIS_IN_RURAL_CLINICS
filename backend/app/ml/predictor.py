import json
import os
import datetime
from pymongo.database import Database

from ..schemas import Patient, HealthRecord
from ..config import settings
from .preprocessing import (
    preprocess_diabetes_input,
    preprocess_hypertension_input,
    preprocess_maternal_input,
    MLPreprocessingError,
    MLDataUnavailableError
)
from .model_registry import load_ml_model
from .explainability import explain_prediction
from ..services.notification import create_system_alert


def _extract_id(obj, default=""):
    if hasattr(obj, "id") and getattr(obj, "id") is not None:
        return str(obj.id)
    if isinstance(obj, dict):
        if obj.get("id") is not None:
            return str(obj["id"])
        if obj.get("_id") is not None:
            return str(obj["_id"])
    return default


def _resolve_risk_config_path() -> str:
    if os.path.isabs(settings.RISK_CONFIG_PATH):
        return settings.RISK_CONFIG_PATH
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return os.path.join(project_root, settings.RISK_CONFIG_PATH)


def predict_risk(
    db: Database,
    health_record: HealthRecord,
    patient: Patient,
    model_name: str
):
    """
    Run machine learning risk prediction for a patient's health record.
    Supports active models: DIABETES, HYPERTENSION, MATERNAL.
    Saves predictions, maps contributing factors, and triggers high-risk alerts.
    """
    model_name_upper = model_name.upper()

    # 1. Preprocess data based on selected model
    try:
        if model_name_upper == 'DIABETES':
            input_df = preprocess_diabetes_input(health_record, patient)
            disease_display = "Diabetes Risk"
        elif model_name_upper == 'HYPERTENSION':
            input_df = preprocess_hypertension_input(health_record, patient)
            disease_display = "Hypertension/Cardiovascular Risk"
        elif model_name_upper == 'MATERNAL':
            input_df = preprocess_maternal_input(health_record, patient)
            disease_display = "Maternal Health Risk"
        else:
            raise ValueError(f"Unsupported model: {model_name}. Supported models: DIABETES, HYPERTENSION, MATERNAL.")
    except MLDataUnavailableError as e:
        return _create_unavailable_prediction(
            db, health_record, patient, model_name_upper, str(e)
        )
    except MLPreprocessingError as e:
        raise ValueError(str(e))

    # 2. Load model pipeline
    pipeline = load_ml_model(model_name_upper)

    # 3. Perform inference
    try:
        probabilities = pipeline.predict_proba(input_df)
        probability = float(probabilities[0][1])
    except Exception as e:
        raise ValueError(f"Inference error during ML prediction: {str(e)}")

    # 4. Determine risk level using configurable thresholds
    low_thresh = 0.40
    high_thresh = 0.70

    config_path = _resolve_risk_config_path()
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r') as f:
                config = json.load(f)
                low_thresh = float(config.get("low_threshold", 0.40))
                high_thresh = float(config.get("high_threshold", 0.70))
        except Exception as e:
            print(f"Failed to load risk threshold config, using defaults: {str(e)}")

    if probability < low_thresh:
        risk_level = 'LOW'
    elif probability < high_thresh:
        risk_level = 'MEDIUM'
    else:
        risk_level = 'HIGH'

    # 5. Calculate contributing factors (Local Explainability)
    factors_list = explain_prediction(model_name_upper, input_df)

    # 6. Save Prediction to Database
    prediction_result = "Positive" if probability >= 0.50 else "Negative"

    model_version = "1.0.0"
    if hasattr(pipeline, 'version'):
        model_version = pipeline.version
    elif isinstance(pipeline, dict) and 'version' in pipeline:
        model_version = pipeline['version']

    patient_id = _extract_id(patient)
    hr_id = _extract_id(health_record)

    db_prediction_dict = {
        "patient_id": patient_id,
        "health_record_id": hr_id,
        "model_name": model_name_upper,
        "disease": disease_display,
        "probability": str(probability),
        "risk_level": risk_level,
        "prediction_result": prediction_result,
        "model_version": model_version,
        "predicted_at": datetime.datetime.utcnow().isoformat()
    }

    result = db.predictions.insert_one(db_prediction_dict)
    db_prediction_id = str(result.inserted_id)

    # 7. Save prediction factors
    factors_to_insert = []
    for factor in factors_list:
        factors_to_insert.append({
            "prediction_id": db_prediction_id,
            "feature_name": factor["feature_name"],
            "feature_value": factor["feature_value"],
            "importance": str(factor["importance"]),
            "direction": factor["direction"]
        })
    if factors_to_insert:
        db.prediction_factors.insert_many([dict(f) for f in factors_to_insert])

    # 8. Trigger Alert System if risk level is HIGH
    if risk_level == 'HIGH' and patient_id:
        patient_name = getattr(patient, 'name', None) or (patient.get('name') if isinstance(patient, dict) else 'Patient')
        patient_code = getattr(patient, 'patient_code', None) or (patient.get('patient_code') if isinstance(patient, dict) else '')
        area_name = getattr(patient, 'area_name', None) or "Assigned Area"
        doc_msg = (
            f"High Risk Alert: Patient {patient_name} ({patient_code}) in {area_name} "
            f"has an {int(probability * 100)}% predicted risk of {disease_display}."
        )
        create_system_alert(
            db=db,
            patient_id=patient_id,
            prediction_id=db_prediction_id,
            alert_type='RISK_ALERT',
            recipient_type='DOCTOR',
            message=doc_msg,
            channel='DASHBOARD'
        )

        pat_msg = (
            "Health Alert: Your recent health assessment indicates an elevated health risk. "
            "Please contact your clinic or healthcare provider for further clinical evaluation."
        )
        create_system_alert(
            db=db,
            patient_id=patient_id,
            prediction_id=db_prediction_id,
            alert_type='SMS_ALERT',
            recipient_type='PATIENT',
            message=pat_msg,
            channel='SMS'
        )

    db_prediction_dict["_id"] = db_prediction_id
    db_prediction_dict["factors"] = factors_to_insert
    return db_prediction_dict


def _create_unavailable_prediction(db, health_record, patient, model_name, reason):
    """
    Create and persist an UNAVAILABLE prediction when required clinical/
    laboratory data is not applicable or absent.
    """
    _DISEASE_DISPLAY = {
        'DIABETES': 'Diabetes Risk',
        'HYPERTENSION': 'Hypertension/Cardiovascular Risk',
        'MATERNAL': 'Maternal Health Risk',
    }
    disease_display = _DISEASE_DISPLAY.get(model_name, f"{model_name.replace('_', ' ').title()} Risk")

    patient_id = _extract_id(patient)
    hr_id = _extract_id(health_record)

    db_prediction_dict = {
        "patient_id": patient_id,
        "health_record_id": hr_id,
        "model_name": model_name,
        "disease": disease_display,
        "probability": "0.0",
        "risk_level": "UNAVAILABLE",
        "prediction_result": f"Assessment unavailable — {reason}",
        "model_version": "1.0.0",
        "predicted_at": datetime.datetime.utcnow().isoformat()
    }

    result = db.predictions.insert_one(db_prediction_dict)
    db_prediction_dict["_id"] = str(result.inserted_id)
    db_prediction_dict["factors"] = []
    return db_prediction_dict
