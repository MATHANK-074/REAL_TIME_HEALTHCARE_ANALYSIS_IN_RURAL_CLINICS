import pandas as pd

class MLPreprocessingError(Exception):
    pass

class MLDataUnavailableError(Exception):
    """Raised when required clinical/laboratory data fields are not applicable or absent."""
    pass


def _extract_bp(health_record):
    """Return (systolic_bp, diastolic_bp) ints, falling back to parsing blood_pressure string."""
    sys_bp = getattr(health_record, "systolic_bp", None)
    dia_bp = getattr(health_record, "diastolic_bp", None)
    if (sys_bp is None or dia_bp is None) and getattr(health_record, "blood_pressure", None):
        bp_str = str(health_record.blood_pressure)
        if "/" in bp_str:
            try:
                s_val, d_val = bp_str.split("/", 1)
                if sys_bp is None:
                    sys_bp = int(s_val.strip())
                if dia_bp is None:
                    dia_bp = int(d_val.strip())
            except Exception:
                pass
    return sys_bp, dia_bp


def _extract_blood_glucose(health_record):
    """Return blood glucose int, falling back to fasting or random blood sugar fields."""
    glucose = getattr(health_record, "blood_glucose", None)
    if glucose is None and getattr(health_record, "blood_sugar_fasting", None) is not None:
        glucose = int(float(health_record.blood_sugar_fasting))
    elif glucose is None and getattr(health_record, "blood_sugar_random", None) is not None:
        glucose = int(float(health_record.blood_sugar_random))
    return glucose


def preprocess_diabetes_input(health_record, patient) -> pd.DataFrame:
    """
    Map general HealthRecord/Patient model fields to Pima Indians Diabetes features:
    Pregnancies, Glucose, BloodPressure, SkinThickness, Insulin, BMI, DiabetesPedigreeFunction, Age
    """
    blood_glucose = _extract_blood_glucose(health_record)
    if blood_glucose is None:
        raise MLPreprocessingError("Blood glucose is required for diabetes risk prediction.")

    if health_record.bmi is None:
        if health_record.weight and health_record.height:
            w = float(health_record.weight)
            h = float(health_record.height)
            if h > 3.0:
                h /= 100.0  # cm to m
            if h <= 0:
                raise MLPreprocessingError("Height must be greater than zero for BMI calculation.")
            bmi = w / (h * h)
        else:
            raise MLPreprocessingError("BMI (or weight & height) is required for diabetes risk prediction.")
    else:
        bmi = float(health_record.bmi)

    _, dia_bp = _extract_bp(health_record)
    bp = int(dia_bp) if dia_bp is not None else 80

    skin_thickness = 20.0
    pedigree = 0.47

    insulin = int(health_record.insulin) if health_record.insulin is not None else 0

    pregnancies = int(health_record.pregnancies) if health_record.pregnancies is not None else 0
    if str(patient.gender).lower() == 'male':
        pregnancies = 0

    data = {
        "Pregnancies": [pregnancies],
        "Glucose": [int(blood_glucose)],
        "BloodPressure": [bp],
        "SkinThickness": [skin_thickness],
        "Insulin": [insulin],
        "BMI": [bmi],
        "DiabetesPedigreeFunction": [pedigree],
        "Age": [int(patient.age)]
    }

    return pd.DataFrame(data)


def preprocess_hypertension_input(health_record, patient) -> pd.DataFrame:
    """
    Map fields to Cardiovascular Disease features (cardio_train.csv):
    age (days), gender (1: women, 2: men), height (cm), weight (kg), ap_hi (systolic), ap_lo (diastolic),
    cholesterol (1, 2, 3), gluc (1, 2, 3), smoke (0, 1), alco (0, 1), active (0, 1)
    """
    sys_bp, dia_bp = _extract_bp(health_record)
    if sys_bp is None or dia_bp is None:
        raise MLPreprocessingError("Systolic and diastolic blood pressure are required for hypertension risk prediction.")
    if health_record.weight is None or health_record.height is None:
        raise MLPreprocessingError("Height and weight are required for hypertension risk prediction.")

    age_days = int(patient.age * 365.25)
    gender_code = 2 if str(patient.gender).lower() == 'male' else 1

    height_cm = float(health_record.height)
    if height_cm < 3.0:
        height_cm *= 100.0  # m to cm

    weight_kg = float(health_record.weight)

    chol_val = 1
    if health_record.cholesterol is not None:
        c = int(health_record.cholesterol)
        if c >= 240:
            chol_val = 3
        elif c >= 200:
            chol_val = 2

    gluc_val = 1
    blood_glucose = _extract_blood_glucose(health_record)
    if blood_glucose is not None:
        g = int(blood_glucose)
        if g >= 126:
            gluc_val = 3
        elif g >= 100:
            gluc_val = 2

    smoke_val = 1 if str(health_record.smoking_status or '').upper() == 'CURRENT' else 0
    alco_val = 0
    active_val = 1

    data = {
        "age": [age_days],
        "gender": [gender_code],
        "height": [height_cm],
        "weight": [weight_kg],
        "ap_hi": [int(sys_bp)],
        "ap_lo": [int(dia_bp)],
        "cholesterol": [chol_val],
        "gluc": [gluc_val],
        "smoke": [smoke_val],
        "alco": [alco_val],
        "active": [active_val]
    }

    return pd.DataFrame(data)


def preprocess_maternal_input(health_record, patient) -> pd.DataFrame:
    """
    Map fields to Maternal Health Risk features (Maternal Health Risk Data Set.csv):
    Age, SystolicBP, DiastolicBP, BS (mmol/L), BodyTemp (F), HeartRate
    """
    if str(patient.gender).lower() != 'female':
        raise MLDataUnavailableError("Maternal health predictions are only applicable for female patients.")

    sys_bp, dia_bp = _extract_bp(health_record)
    if sys_bp is None or dia_bp is None:
        raise MLPreprocessingError("Systolic and diastolic blood pressure are required for maternal risk prediction.")

    blood_glucose = _extract_blood_glucose(health_record)
    if blood_glucose is None:
        raise MLPreprocessingError("Blood glucose is required for maternal risk prediction.")

    bs_mmol = float(blood_glucose) / 18.0

    temp_f = 98.6
    if health_record.temperature is not None:
        t = float(health_record.temperature)
        if t < 45.0:
            temp_f = (t * 9.0 / 5.0) + 32.0
        else:
            temp_f = t

    heart_rate = int(health_record.heart_rate) if health_record.heart_rate is not None else 80

    data = {
        "Age": [int(patient.age)],
        "SystolicBP": [int(sys_bp)],
        "DiastolicBP": [int(dia_bp)],
        "BS": [bs_mmol],
        "BodyTemp": [temp_f],
        "HeartRate": [heart_rate]
    }

    return pd.DataFrame(data)
