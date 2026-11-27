import uuid
import datetime
from bson import ObjectId
from backend.app.utils.auth import hash_password


def test_patient_portal_full_experience_and_notifications(test_client, real_db, auth_headers_factory):
    """
    Verify the complete Patient Portal experience:
    - Patient logs in using generated portal credentials ({patient_code.lower()}@ruralcare.com).
    - Dashboard, Health + trend_history, History, Predictions + factors, Profile (with Care Team via subdistrict/village), Follow-ups, and Notifications all work.
    - Doctor completing a clinical review creates a PATIENT notification (`CLINICAL_REVIEW_COMPLETED`).
    - Cross-patient data isolation is enforced on follow-ups and patient listing.
    """
    suffix = uuid.uuid4().hex[:6]

    dist_id = str(real_db.districts.insert_one({"name": f"TestDist_{suffix}"}).inserted_id)
    sub_id = str(real_db.subdistricts.insert_one({"name": f"TestTaluk_{suffix}", "district_id": dist_id}).inserted_id)
    vil_id = str(real_db.villages.insert_one({"name": f"TestVillage_{suffix}", "subdistrict_id": sub_id}).inserted_id)
    clinic_id = str(real_db.clinics.insert_one({"clinic_name": f"PHC_{suffix}", "subdistrict_id": sub_id, "village_id": vil_id}).inserted_id)

    nurse_email = f"nurse_pp_{suffix}@ruralcare.test"
    nurse_res = real_db.users.insert_one({
        "name": f"Nurse PP {suffix}",
        "email": nurse_email,
        "password_hash": hash_password("pass"),
        "role": "NURSE",
        "village_id": vil_id,
        "is_active": True,
    })
    nurse_headers = auth_headers_factory(nurse_email, "NURSE")

    # Doctor assigned at subdistrict level ONLY (even while patient has clinic_id)
    doc_email = f"doc_pp_{suffix}@ruralcare.test"
    doc_res = real_db.users.insert_one({
        "name": f"Dr PP {suffix}",
        "email": doc_email,
        "password_hash": hash_password("pass"),
        "role": "DOCTOR",
        "subdistrict_id": sub_id,
        "is_active": True,
    })
    doc_headers = auth_headers_factory(doc_email, "DOCTOR")

    other_patient_id = str(ObjectId())
    other_followup_id = None
    created_patient_id = None
    created_record_id = None
    created_followup_id = None
    patient_user_email = None

    try:
        phone = f"98{uuid.uuid4().int % 10**8:08d}"
        pat_resp = test_client.post(
            "/api/patients",
            json={
                "name": f"Portal Patient {suffix}",
                "age": 48,
                "gender": "Female",
                "phone": phone,
                "village_id": vil_id,
                "clinic_id": clinic_id,
            },
            headers=nurse_headers,
        )
        assert pat_resp.status_code == 201, pat_resp.text
        pat_data = pat_resp.json()
        created_patient_id = pat_data["id"]
        patient_code = pat_data["patient_code"]
        patient_user_email = f"{patient_code.lower()}@ruralcare.com"

        # Log in as the patient using real password (phone)
        login_resp = test_client.post("/api/auth/login", json={"email": patient_user_email, "password": phone})
        assert login_resp.status_code == 200, login_resp.text
        login_json = login_resp.json()
        assert login_json["role"] == "PATIENT"
        assert login_json["patient_id"] == created_patient_id
        patient_headers = {"Authorization": f"Bearer {login_json['access_token']}"}

        # Nurse logs two vitals entries so trend chart has >= 2 points
        for glucose_val in (125, 190):
            hr_resp = test_client.post(
                "/api/health-records",
                json={
                    "patient_id": created_patient_id,
                    "weight": 66.0,
                    "height": 158.0,
                    "systolic_bp": 148,
                    "diastolic_bp": 94,
                    "heart_rate": 84,
                    "temperature": 98.6,
                    "blood_glucose": glucose_val,
                    "cholesterol": 210,
                    "pregnancies": 2,
                    "smoking_status": "NEVER",
                    "symptoms": "Fatigue",
                },
                headers=nurse_headers,
            )
            assert hr_resp.status_code == 201, hr_resp.text
            created_record_id = hr_resp.json()["id"]

        # Doctor reviews assessment in clinical queue
        queue_resp = test_client.get("/api/reviews/queue", headers=doc_headers)
        assert queue_resp.status_code == 200
        matching_q = [q for q in queue_resp.json() if q["patient_id"] == created_patient_id]
        assert len(matching_q) == 1
        rec_id = matching_q[0]["id"]

        dec_resp = test_client.post(
            f"/api/reviews/{rec_id}/decision",
            json={"decision": "APPROVE", "doctor_notes": "Continue diet and schedule BP check"},
            headers=doc_headers,
        )
        assert dec_resp.status_code == 200, dec_resp.text

        # Doctor creates follow-up for this patient + an unrelated patient follow-up for isolation check
        fup_resp = test_client.post(
            "/api/followups",
            json={
                "patient_id": created_patient_id,
                "followup_date": "2026-12-05",
                "reason": "BP & glucose recheck",
                "priority": "HIGH",
            },
            headers=doc_headers,
        )
        assert fup_resp.status_code == 201, fup_resp.text
        created_followup_id = fup_resp.json()["id"]

        other_followup_id = str(
            real_db.followups.insert_one({
                "patient_id": other_patient_id,
                "followup_date": datetime.datetime(2026, 12, 10),
                "reason": "Unrelated patient followup",
                "status": "PENDING",
                "priority": "LOW",
            }).inserted_id
        )

        # 1. Patient Dashboard
        dash_resp = test_client.get("/api/patient/dashboard", headers=patient_headers)
        assert dash_resp.status_code == 200
        dash = dash_resp.json()
        assert dash["latest_assessment_status"] == "Completed"
        assert dash["latest_record"]["doctor_notes"] == "Continue diet and schedule BP check"
        assert dash["next_followup_reason"] == "BP & glucose recheck"
        assert len(dash["predictions"]) >= 1

        # 2. Patient Health & Trends
        health_resp = test_client.get("/api/patient/health", headers=patient_headers)
        assert health_resp.status_code == 200
        health = health_resp.json()
        assert health["latest_visit"] is not None
        assert len(health["trend_history"]) == 2

        # 3. Patient History
        hist_resp = test_client.get("/api/patient/history", headers=patient_headers)
        assert hist_resp.status_code == 200
        hist = hist_resp.json()
        assert len(hist) == 2
        assert hist[0]["record"]["doctor_notes"] == "Continue diet and schedule BP check"
        assert len(hist[0]["predictions"]) >= 1

        # 4. Patient Predictions & Factors
        preds_resp = test_client.get("/api/patient/predictions", headers=patient_headers)
        assert preds_resp.status_code == 200
        preds = preds_resp.json()
        assert len(preds) >= 1
        assert any(p.get("factors") for p in preds)

        # 5. Patient Profile resolves Care Team & Hierarchy even when doctor is subdistrict-scoped
        prof_resp = test_client.get("/api/patient/profile", headers=patient_headers)
        assert prof_resp.status_code == 200
        prof = prof_resp.json()
        assert prof["village_name"] == f"TestVillage_{suffix}"
        assert prof["subdistrict_name"] == f"TestTaluk_{suffix}"
        assert prof["district_name"] == f"TestDist_{suffix}"
        assert f"Nurse PP {suffix}" in (prof.get("nurse_name") or "")
        assert f"Dr PP {suffix}" in (prof.get("doctor_name") or "")

        # 6. Patient Follow-ups (strict isolation)
        pfup_resp = test_client.get("/api/followups", headers=patient_headers)
        assert pfup_resp.status_code == 200
        fup_ids = {f["id"] for f in pfup_resp.json()}
        assert created_followup_id in fup_ids
        assert other_followup_id not in fup_ids

        # 7. Patient Notifications receive both review & followup updates, and mark-read works
        pnotif_resp = test_client.get("/api/notifications", headers=patient_headers)
        assert pnotif_resp.status_code == 200
        notifs = pnotif_resp.json()
        notif_types = {n["type"] for n in notifs}
        assert "CLINICAL_REVIEW_COMPLETED" in notif_types
        assert "FOLLOWUP_UPDATED" in notif_types
        mark_resp = test_client.patch(f"/api/notifications/{notifs[0]['id']}/read", headers=patient_headers)
        assert mark_resp.status_code == 200

        # 8. Patient cannot list all patients
        list_pats_resp = test_client.get("/api/patients", headers=patient_headers)
        assert list_pats_resp.status_code == 403

    finally:
        real_db.users.delete_one({"_id": nurse_res.inserted_id})
        real_db.users.delete_one({"_id": doc_res.inserted_id})
        if patient_user_email:
            real_db.users.delete_one({"email": patient_user_email})
        if created_patient_id:
            real_db.patients.delete_one({"_id": ObjectId(created_patient_id)})
            real_db.health_records.delete_many({"patient_id": created_patient_id})
            real_db.predictions.delete_many({"patient_id": created_patient_id})
            real_db.clinical_recommendations.delete_many({"patient_id": created_patient_id})
            real_db.doctor_reviews.delete_many({"patient_id": created_patient_id})
            real_db.followups.delete_many({"patient_id": created_patient_id})
            real_db.alerts.delete_many({"patient_id": created_patient_id})
            real_db.notifications.delete_many({"patient_id": created_patient_id})
        if other_followup_id:
            real_db.followups.delete_one({"_id": ObjectId(other_followup_id)})
        real_db.clinics.delete_one({"_id": ObjectId(clinic_id)})
        real_db.villages.delete_one({"_id": ObjectId(vil_id)})
        real_db.subdistricts.delete_one({"_id": ObjectId(sub_id)})
        real_db.districts.delete_one({"_id": ObjectId(dist_id)})


def test_admin_register_requires_admin_and_creates_staff(test_client, real_db, auth_headers_factory):
    """Verify POST /api/auth/register requires ADMIN auth and succeeds with admin Bearer token."""
    suffix = uuid.uuid4().hex[:6]
    admin_email = f"admin_reg_{suffix}@ruralcare.test"
    new_doc_email = f"new_doc_{suffix}@ruralcare.test"

    admin_res = real_db.users.insert_one({
        "name": f"Admin {suffix}",
        "email": admin_email,
        "password_hash": hash_password("pass"),
        "role": "ADMIN",
        "is_active": True,
    })
    admin_headers = auth_headers_factory(admin_email, "ADMIN")

    try:
        # Unauthenticated rejected
        unauth = test_client.post("/api/auth/register", json={
            "name": "NoAuth", "email": new_doc_email, "password": "Password123", "role": "DOCTOR"
        })
        assert unauth.status_code == 401

        # Authenticated admin succeeds
        created = test_client.post("/api/auth/register", json={
            "name": f"Registered Doctor {suffix}",
            "email": new_doc_email,
            "password": "Password123",
            "role": "DOCTOR",
        }, headers=admin_headers)
        assert created.status_code == 201, created.text
        assert created.json()["email"] == new_doc_email
        assert created.json()["role"] == "DOCTOR"
    finally:
        real_db.users.delete_one({"_id": admin_res.inserted_id})
        real_db.users.delete_one({"email": new_doc_email})
