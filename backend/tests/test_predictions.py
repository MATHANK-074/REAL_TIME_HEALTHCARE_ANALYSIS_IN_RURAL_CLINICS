import pytest
import math
from backend.app.schemas import Patient, HealthRecord
from backend.app.ml.predictor import predict_risk
from backend.app.ml.model_registry import get_model_metrics

def test_model_metrics_available():
    """Verify evaluation metrics come from real evaluation file for active models."""
    metrics = get_model_metrics()
    assert isinstance(metrics, dict)
    assert "DIABETES" in metrics
    assert "HYPERTENSION" in metrics
    assert "MATERNAL" in metrics
    assert metrics["DIABETES"]["accuracy"] is not None

def test_diabetes_prediction(real_db):
    """Verify Diabetes prediction produces valid probability [0, 1] and risk level."""
    patient = Patient(name="Test Patient", age=45, gender="Female", patient_code="RH-T01")
    record = HealthRecord(
        patient_id="dummy_patient",
        recorded_by="sys",
        recorded_at="2026-10-18T00:00:00",
        blood_glucose=140,
        diastolic_bp=85,
        bmi=28.5,
        pregnancies=2,
        insulin=80
    )
    res = predict_risk(real_db, record, patient, "DIABETES")
    prob = float(res.get("probability", -1))
    assert 0.0 <= prob <= 1.0
    assert not math.isnan(prob)
    assert res.get("risk_level") in ["LOW", "MEDIUM", "HIGH"]
    assert len(res.get("factors", [])) > 0
    if "_id" in res:
        real_db.predictions.delete_one({"_id": res["_id"]})
        real_db.prediction_factors.delete_many({"prediction_id": str(res["_id"])})

def test_hypertension_prediction(real_db):
    """Verify Hypertension prediction produces valid probability and risk level."""
    patient = Patient(name="Test Patient Cardio", age=55, gender="Male", patient_code="RH-T02")
    record = HealthRecord(
        patient_id="dummy_patient",
        recorded_by="sys",
        recorded_at="2026-10-18T00:00:00",
        systolic_bp=150,
        diastolic_bp=95,
        height=170.0,
        weight=80.0,
        cholesterol=210,
        blood_glucose=105,
        smoking_status="CURRENT"
    )
    res = predict_risk(real_db, record, patient, "HYPERTENSION")
    prob = float(res.get("probability", -1))
    assert 0.0 <= prob <= 1.0
    assert not math.isnan(prob)
    assert res.get("risk_level") in ["LOW", "MEDIUM", "HIGH"]
    assert len(res.get("factors", [])) > 0
    if "_id" in res:
        real_db.predictions.delete_one({"_id": res["_id"]})
        real_db.prediction_factors.delete_many({"prediction_id": str(res["_id"])})

def test_maternal_prediction(real_db):
    """Verify Maternal health risk prediction produces valid probability and risk level for female patient."""
    patient = Patient(name="Test Patient Maternal", age=28, gender="Female", patient_code="RH-T03")
    record = HealthRecord(
        patient_id="dummy_patient",
        recorded_by="sys",
        recorded_at="2026-10-18T00:00:00",
        systolic_bp=135,
        diastolic_bp=90,
        blood_glucose=170,
        temperature=98.8,
        heart_rate=90
    )
    res = predict_risk(real_db, record, patient, "MATERNAL")
    prob = float(res.get("probability", -1))
    assert 0.0 <= prob <= 1.0
    assert not math.isnan(prob)
    assert res.get("risk_level") in ["LOW", "MEDIUM", "HIGH"]
    assert len(res.get("factors", [])) > 0
    if "_id" in res:
        real_db.predictions.delete_one({"_id": res["_id"]})
        real_db.prediction_factors.delete_many({"prediction_id": str(res["_id"])})
