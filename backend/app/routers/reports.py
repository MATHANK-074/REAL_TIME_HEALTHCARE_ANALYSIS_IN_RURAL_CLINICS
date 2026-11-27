import csv
import io
import datetime
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pymongo.database import Database
from bson import ObjectId

from ..database import get_db
from ..schemas import User
from .auth import get_current_user, require_role
from .patients import enforce_patient_area_access, find_by_id, build_doctor_patient_filter, _id_variants

router = APIRouter(prefix="/reports", tags=["Reports & Analytics Export"])


@router.get("/patient-summary/{patient_id}")
def get_patient_clinical_summary(
    patient_id: str,
    db: Database = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Returns a unified, comprehensive payload for official printable clinical report.
    """
    patient = find_by_id(db.patients, patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    enforce_patient_area_access(current_user, patient, db)
    pid_str = str(patient["_id"])

    village_name = "N/A"
    subdistrict_name = "N/A"
    district_name = "N/A"
    if patient.get("village_id"):
        v = find_by_id(db.villages, patient["village_id"])
        if v:
            village_name = v.get("name", "N/A")
            if v.get("subdistrict_id"):
                sub = find_by_id(db.subdistricts, v["subdistrict_id"])
                if sub:
                    subdistrict_name = sub.get("name", "N/A")
                    if sub.get("district_id"):
                        d = find_by_id(db.districts, sub["district_id"])
                        if d:
                            district_name = d.get("name", "N/A")

    clinic_name = "Primary Health Centre (PHC)"
    if patient.get("clinic_id"):
        c = find_by_id(db.clinics, patient["clinic_id"])
        if c:
            clinic_name = c.get("clinic_name", clinic_name)

    records = list(db.health_records.find({"patient_id": {"$in": _id_variants(pid_str)}}).sort("recorded_at", -1).limit(5))
    for r in records:
        r["id"] = str(r["_id"])
        del r["_id"]

    preds = list(db.predictions.find({"patient_id": {"$in": _id_variants(pid_str)}}).sort("predicted_at", -1).limit(5))
    for pr in preds:
        pr["id"] = str(pr["_id"])
        del pr["_id"]

    followups = list(db.followups.find({"patient_id": {"$in": _id_variants(pid_str)}}).sort("followup_date", -1).limit(3))
    for f in followups:
        f["id"] = str(f["_id"])
        del f["_id"]

    latest_review = None
    if records and records[0].get("doctor_notes"):
        latest_review = {
            "doctor_notes": records[0].get("doctor_notes"),
            "review_status": records[0].get("review_status", "REVIEWED"),
            "reviewed_at": records[0].get("reviewed_at"),
            "reviewed_by": records[0].get("reviewed_by")
        }

    report_id = f"RPT-{patient.get('patient_code', 'PAT')}-{datetime.datetime.utcnow().strftime('%Y%m%d%H%M')}"

    return {
        "report_id": report_id,
        "generated_at": datetime.datetime.utcnow().isoformat(),
        "generated_by": current_user.get("name", "Medical Officer"),
        "patient": {
            "id": pid_str,
            "patient_code": patient.get("patient_code", "N/A"),
            "name": patient.get("name", "N/A"),
            "age": patient.get("age"),
            "gender": patient.get("gender"),
            "phone": patient.get("phone", "N/A"),
            "blood_group": patient.get("blood_group", "N/A"),
            "emergency_contact": patient.get("emergency_contact", "N/A"),
            "address": patient.get("address", "N/A"),
            "existing_disease": patient.get("existing_disease", "None"),
            "allergies": patient.get("allergies", "None"),
            "village": village_name,
            "subdistrict": subdistrict_name,
            "district": district_name,
            "clinic": clinic_name
        },
        "latest_vitals": records[0] if records else None,
        "vitals_history": records,
        "latest_prediction": preds[0] if preds else None,
        "predictions_history": preds,
        "followups": followups,
        "clinical_review": latest_review
    }


@router.get("/export/patients")
def export_patients_csv(
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["ADMIN", "DOCTOR"]))
):
    """Export authorized patient population with latest vitals and AI risk flags to CSV."""
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Patient Code", "Name", "Age", "Gender", "Phone", "Blood Group",
        "Village", "Subdistrict", "Existing Disease", "Allergies",
        "Latest Systolic BP", "Latest Diastolic BP", "Latest Blood Glucose",
        "Latest BMI", "Latest Heart Rate", "AI Risk Level", "AI Risk Probability",
        "AI Assessed Disease", "Registration Date"
    ])

    p_filter = {}
    if current_user.get("role") == "DOCTOR":
        doc_filter = build_doctor_patient_filter(current_user, db)
        p_filter = doc_filter if doc_filter else {"_id": None}

    patients = list(db.patients.find(p_filter).sort("created_at", -1))

    villages = {str(v["_id"]): v for v in db.villages.find({})}
    subdistricts = {str(s["_id"]): s for s in db.subdistricts.find({})}

    for p in patients:
        pid_str = str(p["_id"])

        v_name = "N/A"
        sub_name = "N/A"
        if p.get("village_id") and str(p["village_id"]) in villages:
            v = villages[str(p["village_id"])]
            v_name = v.get("name", "N/A")
            if v.get("subdistrict_id") and str(v["subdistrict_id"]) in subdistricts:
                sub_name = subdistricts[str(v["subdistrict_id"])].get("name", "N/A")

        hr = db.health_records.find_one({"patient_id": {"$in": _id_variants(pid_str)}}, sort=[("recorded_at", -1)])
        pred = db.predictions.find_one({"patient_id": {"$in": _id_variants(pid_str)}}, sort=[("predicted_at", -1)])

        writer.writerow([
            p.get("patient_code", "N/A"),
            p.get("name", "N/A"),
            p.get("age", "N/A"),
            p.get("gender", "N/A"),
            p.get("phone", "N/A"),
            p.get("blood_group", "N/A"),
            v_name,
            sub_name,
            p.get("existing_disease", "None"),
            p.get("allergies", "None"),
            hr.get("systolic_bp", "N/A") if hr else "N/A",
            hr.get("diastolic_bp", "N/A") if hr else "N/A",
            hr.get("blood_glucose", "N/A") if hr else "N/A",
            hr.get("bmi", "N/A") if hr else "N/A",
            hr.get("heart_rate", "N/A") if hr else "N/A",
            pred.get("risk_level", "UNASSESSED") if pred else "UNASSESSED",
            f"{float(pred.get('probability', 0))*100:.1f}%" if pred and pred.get("probability") else "N/A",
            pred.get("disease", "N/A") if pred else "N/A",
            p.get("created_at", "N/A")
        ])

    output.seek(0)
    filename = f"ruralcare_patients_{datetime.date.today().isoformat()}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/export/field-visits")
def export_field_visits_csv(
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["ADMIN", "DOCTOR"]))
):
    """Export authorized GPS field visits with coordinates, timestamps, and status to CSV."""
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Visit ID", "Patient Code", "Patient Name", "Healthcare Worker",
        "Village", "Latitude", "Longitude", "Accuracy (m)", "Visit Type",
        "Status", "Started At", "Completed At", "Notes"
    ])

    fv_filter = {}
    if current_user.get("role") == "DOCTOR":
        doc_filter = build_doctor_patient_filter(current_user, db)
        allowed_patients = list(db.patients.find(doc_filter or {"_id": None}, {"_id": 1}))
        allowed_pids = [str(p["_id"]) for p in allowed_patients]
        fv_filter = {"patient_id": {"$in": allowed_pids}}

    visits = list(db.field_visits.find(fv_filter).sort("created_at", -1))

    nurses = {str(u["_id"]): u.get("name", "Nurse") for u in db.users.find({"role": "NURSE"})}
    villages = {str(v["_id"]): v.get("name", "Village") for v in db.villages.find({})}

    for fv in visits:
        patient = find_by_id(db.patients, fv.get("patient_id"))
        p_code = patient.get("patient_code", "N/A") if patient else "N/A"
        p_name = patient.get("name", "N/A") if patient else "N/A"
        n_name = nurses.get(str(fv.get("nurse_id")), "Health Worker")
        v_name = villages.get(str(fv.get("village_id")), "Village")

        writer.writerow([
            str(fv["_id"]),
            p_code,
            p_name,
            n_name,
            v_name,
            fv.get("latitude", "N/A"),
            fv.get("longitude", "N/A"),
            fv.get("accuracy", "N/A"),
            fv.get("visit_type", "REGULAR"),
            fv.get("status", "STARTED"),
            fv.get("started_at", "N/A"),
            fv.get("completed_at", "N/A"),
            fv.get("notes", "N/A")
        ])

    output.seek(0)
    filename = f"ruralcare_gps_field_visits_{datetime.date.today().isoformat()}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


@router.get("/export/village-summary")
def export_village_summary_csv(
    db: Database = Depends(get_db),
    current_user: User = Depends(require_role(["ADMIN", "DOCTOR"]))
):
    """Export aggregated village health metrics and high-risk case loads to CSV."""
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Village Name", "Taluk / Subdistrict", "District",
        "Total Registered Patients", "High Risk Patients",
        "Medium Risk Patients", "Low Risk Patients", "Pending Follow-ups"
    ])

    v_filter = {}
    if current_user.get("role") == "DOCTOR":
        user_sub = current_user.get("subdistrict_id")
        if not user_sub and current_user.get("clinic_id"):
            c_doc = find_by_id(db.clinics, current_user.get("clinic_id"))
            if c_doc and c_doc.get("subdistrict_id"):
                user_sub = str(c_doc.get("subdistrict_id"))
        v_filter = {"subdistrict_id": {"$in": _id_variants(user_sub)}} if user_sub else {"_id": None}

    villages = list(db.villages.find(v_filter))
    subdistricts = {str(s["_id"]): s for s in db.subdistricts.find({})}
    districts = {str(d["_id"]): d for d in db.districts.find({})}

    for v in villages:
        vid_str = str(v["_id"])
        sub_name = "N/A"
        dist_name = "N/A"

        if v.get("subdistrict_id") and str(v["subdistrict_id"]) in subdistricts:
            sub = subdistricts[str(v["subdistrict_id"])]
            sub_name = sub.get("name", "N/A")
            if sub.get("district_id") and str(sub["district_id"]) in districts:
                dist_name = districts[str(sub["district_id"])].get("name", "N/A")

        patients = list(db.patients.find({"village_id": {"$in": _id_variants(vid_str)}}, {"_id": 1}))
        total_p = len(patients)
        p_ids = [str(p["_id"]) for p in patients]

        high_c = 0
        med_c = 0
        low_c = 0
        if p_ids:
            for pid in p_ids:
                pred = db.predictions.find_one({"patient_id": {"$in": _id_variants(pid)}}, sort=[("predicted_at", -1)])
                if pred:
                    rl = pred.get("risk_level")
                    if rl == "HIGH":
                        high_c += 1
                    elif rl == "MEDIUM":
                        med_c += 1
                    elif rl == "LOW":
                        low_c += 1

        pending_fu = db.followups.count_documents({"patient_id": {"$in": p_ids}, "status": "PENDING"}) if p_ids else 0

        writer.writerow([
            v.get("name", "N/A"),
            sub_name,
            dist_name,
            total_p,
            high_c,
            med_c,
            low_c,
            pending_fu
        ])

    output.seek(0)
    filename = f"ruralcare_village_health_summary_{datetime.date.today().isoformat()}.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
