"""
End-to-end verification of all 24 CampusCare requirements:
auth, privacy/consent, attachments, workflow, staff isolation, AI analysis,
similarity detection, dual AI assistants, MCP tools, notifications, chat persistence.
"""

import io
from tests.conftest import auth_headers


# Minimal valid 1x1 PNG image bytes
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0"
    b"\x00\x00\x03\x01\x01\x00\x18\xdd\x8d\xb0\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _register_and_login_student(client, meta, prn: str, email: str, name: str):
    dept_id = meta["departments"][0]["id"]
    course_id = meta["courses"][0]["id"]
    hostel_id = meta["hostels"][0]["id"]

    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": name,
            "prn": prn,
            "email": email,
            "password": "StudentPass123",
            "department_id": dept_id,
            "course_id": course_id,
            "academic_year": "TE",
            "semester": "6",
            "division": "A",
            "is_hostel_resident": True,
            "hostel_id": hostel_id,
            "room_number": "A-204",
            "phone_number": "9876543210",
            # Attempt role escalation (must be ignored by backend schema)
            "role": "admin",
            "is_super_admin": True,
        },
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/api/auth/login", json={"email": email, "password": "StudentPass123"})
    assert login.status_code == 200, login.text
    data = login.json()
    assert data["user"]["role"] == "student"
    assert data["user"]["is_super_admin"] is False
    return data["access_token"], data["user"]


def test_student_division_limit_is_50_characters(client, meta):
    registration = {
        "full_name": "Division Length Student",
        "prn": "PRN-LONG-DIVISION",
        "email": "long-division@college.edu",
        "password": "StudentPass123",
        "department_id": meta["departments"][0]["id"],
        "course_id": meta["courses"][0]["id"],
        "academic_year": "TE",
        "semester": "6",
        "division": "D" * 50,
        "is_hostel_resident": False,
    }
    response = client.post("/api/auth/register", json=registration)
    assert response.status_code == 201, response.text

    token = client.post(
        "/api/auth/login",
        json={"email": registration["email"], "password": registration["password"]},
    ).json()["access_token"]
    profile = client.get("/api/auth/me", headers=auth_headers(token))
    assert profile.status_code == 200
    assert profile.json()["division"] == "D" * 50

    too_long = {**registration, "prn": "PRN-LONG-DIVISION-2", "email": "too-long-division@college.edu", "division": "D" * 51}
    rejected = client.post("/api/auth/register", json=too_long)
    assert rejected.status_code == 422


def test_full_campuscare_scenarios(client, meta, admin_token):
    # 1 & 2. Student A creates account and logs in
    s1_token, s1_user = _register_and_login_student(
        client, meta, "PRN2026001", "student1@college.edu", "Aarav Sharma"
    )
    # Second student for cross-account isolation tests
    s2_token, _ = _register_and_login_student(
        client, meta, "PRN2026002", "student2@college.edu", "Diya Patel"
    )

    # Duplicate PRN/email rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Duplicate",
            "prn": "PRN2026001",
            "email": "dup@college.edu",
            "password": "StudentPass123",
            "department_id": meta["departments"][0]["id"],
            "course_id": meta["courses"][0]["id"],
            "academic_year": "SE",
            "semester": "4",
            "division": "B",
            "is_hostel_resident": False,
        },
    )
    assert dup.status_code == 409

    # 3 & 5 & 6. Student submits campus complaint with optional image and share_identity=False (DEFAULT)
    c1_resp = client.post(
        "/api/student/complaints",
        headers=auth_headers(s1_token),
        data={
            "title": "Exposed electrical wiring in Lab 3",
            "main_category": "Campus",
            "subcategory": "Electricity",
            "description": "There is an exposed wire near row 2 causing sparks in Computer Lab 3.",
            "location": "Main Building Lab 3",
            "room_number": "302",
            "share_identity": "false",
        },
        files={"image": ("spark_photo.png", io.BytesIO(TINY_PNG), "image/png")},
    )
    assert c1_resp.status_code == 201, c1_resp.text
    c1_id = c1_resp.json()["id"]
    c1_code = c1_resp.json()["complaint_code"]
    assert c1_code.startswith("CC-")
    assert c1_resp.json()["share_identity"] is False

    # Reject invalid disguised file upload
    bad_upload = client.post(
        "/api/student/complaints",
        headers=auth_headers(s1_token),
        data={
            "title": "Bad file test",
            "main_category": "Campus",
            "subcategory": "Other",
            "description": "Trying to upload a fake PNG executable payload.",
            "location": "Library",
            "share_identity": "false",
        },
        files={"image": ("malware.png", io.BytesIO(b"MZ_NOT_A_PNG"), "image/png")},
    )
    assert bad_upload.status_code == 400

    # 4. Student submits hostel complaint with similar issue for duplicate detection
    c2_resp = client.post(
        "/api/student/complaints",
        headers=auth_headers(s1_token),
        data={
            "title": "Major water leakage in hostel washroom",
            "main_category": "Hostel",
            "subcategory": "Water Supply",
            "description": "Water pipe is bursting and flooding the second floor corridor.",
            "location": "Boys Hostel A Floor 2",
            "hostel_name": "Boys Hostel A",
            "room_number": "A-204",
            "share_identity": "false",
        },
    )
    assert c2_resp.status_code == 201, c2_resp.text
    c2_id = c2_resp.json()["id"]

    # 18. Another student submits very similar campus electrical complaint (for duplicate detection)
    c_sim_resp = client.post(
        "/api/student/complaints",
        headers=auth_headers(s2_token),
        data={
            "title": "Sparking exposed wire in Computer Lab 3",
            "main_category": "Campus",
            "subcategory": "Electricity",
            "description": "Sparks coming from exposed electrical wiring near the benches in Lab 3.",
            "location": "Main Building Lab 3",
            "share_identity": "false",
        },
    )
    assert c_sim_resp.status_code == 201, c_sim_resp.text

    # 7. Admin views identity-protected complaint -> MUST NOT see name, PRN, email, phone, or creator ID
    admin_c1 = client.get(f"/api/complaints/{c1_id}", headers=auth_headers(admin_token))
    assert admin_c1.status_code == 200, admin_c1.text
    body = admin_c1.json()
    assert body["identity_display"] == "Anonymous / Identity Protected"
    assert "disclosed_student" not in body
    assert "Aarav" not in admin_c1.text
    assert "PRN2026001" not in admin_c1.text
    assert "student1@college.edu" not in admin_c1.text
    assert "created_by_user_id" not in admin_c1.text
    # Similar complaint detected!
    assert len(body["similar_complaints"]) >= 1
    # 16 & 17. AI analysis ran & recommended Critical priority for exposed electrical wire / sparks
    assert body["ai_priority"] == "Critical"
    assert body["latest_ai_analysis"] is not None

    # PRN search MUST NOT expose identity-protected complaint!
    prn_search = client.get("/api/admin/complaints?search=PRN2026001", headers=auth_headers(admin_token))
    assert prn_search.status_code == 200
    assert prn_search.json()["total"] == 0

    # Student 2 CANNOT access Student 1's complaint by ID manipulation
    s2_intrude = client.get(f"/api/complaints/{c1_id}", headers=auth_headers(s2_token))
    assert s2_intrude.status_code == 404

    # 8 & 9. Student explicitly shares identity -> Authorized admin can see disclosed identity
    c_shared_resp = client.post(
        "/api/student/complaints",
        headers=auth_headers(s1_token),
        data={
            "title": "Projector not turning on in Room 101",
            "main_category": "Campus",
            "subcategory": "Classroom Maintenance",
            "description": "The HDMI port on the ceiling projector does not detect laptops.",
            "location": "Academic Block Room 101",
            "share_identity": "true",
        },
    )
    assert c_shared_resp.status_code == 201
    c_shared_id = c_shared_resp.json()["id"]

    admin_shared = client.get(f"/api/complaints/{c_shared_id}", headers=auth_headers(admin_token))
    assert admin_shared.status_code == 200
    shared_body = admin_shared.json()
    assert shared_body["disclosed_student"]["full_name"] == "Aarav Sharma"
    assert shared_body["disclosed_student"]["prn"] == "PRN2026001"
    assert shared_body["identity_consented_at"] is not None

    # Disclosed identity access recorded in audit logs!
    audit = client.get("/api/admin/audit-logs?action=VIEW_DISCLOSED_IDENTITY", headers=auth_headers(admin_token))
    assert audit.status_code == 200
    assert audit.json()["total"] >= 1

    # PRN search now finds ONLY the explicitly shared complaint (total == 1, NOT 3!)
    prn_search_after = client.get("/api/admin/complaints?search=PRN2026001", headers=auth_headers(admin_token))
    assert prn_search_after.json()["total"] == 1
    assert prn_search_after.json()["items"][0]["id"] == c_shared_id

    # Create two departments' staff members to test strict department isolation
    depts = {d["name"]: d["id"] for d in meta["departments"]}
    elec_dept_id = depts["Electrical"]
    hostel_dept_id = depts["Hostel"]

    st1_create = client.post(
        "/api/admin/staff",
        headers=auth_headers(admin_token),
        json={
            "full_name": "Electrician Ravi",
            "email": "ravi.elec@campuscare.edu",
            "password": "StaffPassword123",
            "department_ids": [elec_dept_id],
            "can_view_disclosed_identity": False,
        },
    )
    assert st1_create.status_code == 201
    st1_id = st1_create.json()["id"]

    st2_create = client.post(
        "/api/admin/staff",
        headers=auth_headers(admin_token),
        json={
            "full_name": "Warden Meera",
            "email": "meera.hostel@campuscare.edu",
            "password": "StaffPassword123",
            "department_ids": [hostel_dept_id],
            "can_view_disclosed_identity": False,
        },
    )
    assert st2_create.status_code == 201

    st1_token = client.post(
        "/api/auth/login", json={"email": "ravi.elec@campuscare.edu", "password": "StaffPassword123"}
    ).json()["access_token"]
    st2_token = client.post(
        "/api/auth/login", json={"email": "meera.hostel@campuscare.edu", "password": "StaffPassword123"}
    ).json()["access_token"]

    # 11. Admin assigns c1 (Electrical) to Ravi, c2 (Hostel) to Hostel dept
    assign1 = client.post(
        f"/api/admin/complaints/{c1_id}/assign",
        headers=auth_headers(admin_token),
        json={"department_id": elec_dept_id, "staff_user_id": st1_id, "remarks": "Inspect immediately"},
    )
    assert assign1.status_code == 200
    assert assign1.json()["status"] == "Assigned"

    assign2 = client.post(
        f"/api/admin/complaints/{c2_id}/assign",
        headers=auth_headers(admin_token),
        json={"department_id": hostel_dept_id, "remarks": "Fix pipe leak"},
    )
    assert assign2.status_code == 200

    # 10 & 24. Staff CANNOT access other department's complaint or protected student info
    assert client.get(f"/api/complaints/{c2_id}", headers=auth_headers(st1_token)).status_code == 404
    assert client.get(f"/api/complaints/{c1_id}", headers=auth_headers(st2_token)).status_code == 404
    st1_view = client.get(f"/api/complaints/{c1_id}", headers=auth_headers(st1_token))
    assert st1_view.status_code == 200
    assert "Aarav" not in st1_view.text
    assert "PRN2026001" not in st1_view.text

    # Also staff cannot see admin routes
    assert client.get("/api/admin/dashboard", headers=auth_headers(st1_token)).status_code == 403
    # Staff cannot see shared identity complaint unless admin authorized staff identity
    client.post(
        f"/api/admin/complaints/{c_shared_id}/assign",
        headers=auth_headers(admin_token),
        json={"department_id": elec_dept_id, "staff_user_id": st1_id, "allow_staff_identity": False},
    )
    st1_shared = client.get(f"/api/complaints/{c_shared_id}", headers=auth_headers(st1_token))
    assert st1_shared.status_code == 200
    assert "disclosed_student" not in st1_shared.json()

    # 12 & 13. Staff updates progress and uploads resolution evidence
    prog = client.post(
        f"/api/staff/complaints/{c1_id}/progress",
        headers=auth_headers(st1_token),
        json={"new_status": "In Progress", "remarks": "Isolated circuit and replacing wiring."},
    )
    assert prog.status_code == 200

    ev = client.post(
        f"/api/complaints/{c1_id}/attachments",
        headers=auth_headers(st1_token),
        data={"kind": "resolution_evidence"},
        files={"file": ("repaired.png", io.BytesIO(TINY_PNG), "image/png")},
    )
    assert ev.status_code == 200

    res = client.post(
        f"/api/staff/complaints/{c1_id}/progress",
        headers=auth_headers(st1_token),
        json={"new_status": "Resolved", "resolution_summary": "Replaced damaged wire and tested safety."},
    )
    assert res.status_code == 200

    # Admin verifies closure gate (cannot close without verifying resolution evidence)
    close_unverified = client.post(
        f"/api/admin/complaints/{c1_id}/status",
        headers=auth_headers(admin_token),
        json={"new_status": "Closed", "verify_resolution": False},
    )
    assert close_unverified.status_code == 400

    # 14. Admin verifies resolution and closes complaint
    verify_close = client.post(
        f"/api/admin/complaints/{c1_id}/status",
        headers=auth_headers(admin_token),
        json={"new_status": "Closed", "verify_resolution": True, "remarks": "Verified repair photo."},
    )
    assert verify_close.status_code == 200
    assert verify_close.json()["status"] == "Closed"

    # 15. Student sees updated status & full history (never overwritten)
    s1_detail = client.get(f"/api/complaints/{c1_id}", headers=auth_headers(s1_token))
    assert s1_detail.status_code == 200
    assert s1_detail.json()["status"] == "Closed"
    assert len(s1_detail.json()["status_history"]) >= 4
    assert len(s1_detail.json()["attachments"]) == 2

    # 19 & 22. Student AI Assistant returns ONLY their own complaints & persists after re-login
    chat1 = client.post(
        "/api/ai/student/chat",
        headers=auth_headers(s1_token),
        json={"message": "What is the status of my complaints?"},
    )
    assert chat1.status_code == 200
    sess_id = chat1.json()["session_id"]
    assert c1_code in chat1.json()["assistant_message"]["content"]
    assert c_sim_resp.json()["complaint_code"] not in chat1.json()["assistant_message"]["content"]

    # Re-login and verify chat history persists
    s1_token_2 = client.post(
        "/api/auth/login", json={"email": "student1@college.edu", "password": "StudentPass123"}
    ).json()["access_token"]
    sessions = client.get("/api/ai/student/sessions", headers=auth_headers(s1_token_2)).json()
    assert any(s["id"] == sess_id for s in sessions)
    msgs = client.get(f"/api/ai/student/sessions/{sess_id}/messages", headers=auth_headers(s1_token_2)).json()
    assert len(msgs) == 2

    # Admin CANNOT access student's private AI conversation
    assert client.get(f"/api/ai/admin/sessions/{sess_id}/messages", headers=auth_headers(admin_token)).status_code == 404

    # 20. Admin AI Assistant uses authorized MCP read tools & never leaks protected student identities
    admin_chat = client.post(
        "/api/ai/admin/chat",
        headers=auth_headers(admin_token),
        json={"message": "Show today's complaints and department statistics."},
    )
    assert admin_chat.status_code == 200
    assert "Aarav" not in admin_chat.text
    assert "PRN2026001" not in admin_chat.text
    assert len(admin_chat.json()["assistant_message"]["tool_calls_audit"]) >= 1

    # MCP write operation MUST require explicit confirmed=True
    mcp_unconfirmed = client.post(
        "/api/mcp/execute",
        headers=auth_headers(admin_token),
        json={
            "tool_name": "add_admin_remarks",
            "arguments": {"complaint_identifier": c1_code, "body": "Checking SLA."},
            "confirmed": False,
        },
    )
    assert mcp_unconfirmed.status_code == 409

    mcp_confirmed = client.post(
        "/api/mcp/execute",
        headers=auth_headers(admin_token),
        json={
            "tool_name": "add_admin_remarks",
            "arguments": {"complaint_identifier": c1_code, "body": "Confirmed MCP audit remark."},
            "confirmed": True,
        },
    )
    assert mcp_confirmed.status_code == 200

    # Student CANNOT execute admin MCP tools
    mcp_forbidden = client.post(
        "/api/mcp/execute",
        headers=auth_headers(s1_token),
        json={"tool_name": "get_today_complaints", "arguments": {}},
    )
    assert mcp_forbidden.status_code == 403

    # 21. Unauthenticated requests rejected (using fresh client without session cookies)
    from fastapi.testclient import TestClient
    from app.main import app as fastapi_app

    with TestClient(fastapi_app) as anon_client:
        assert anon_client.get("/api/admin/dashboard").status_code == 401
        assert anon_client.get("/api/student/dashboard").status_code == 401

    # 23. Admin dashboard & today's filter return real DB stats
    today_list = client.get("/api/admin/complaints?date_preset=today", headers=auth_headers(admin_token))
    assert today_list.status_code == 200
    assert today_list.json()["total"] == 4

    dash = client.get("/api/admin/dashboard", headers=auth_headers(admin_token))
    assert dash.status_code == 200
    assert dash.json()["total_complaints"] == 4
    assert dash.json()["registered_today"] == 4

    # Confidential complaint test (Faculty-related concerns)
    conf_resp = client.post(
        "/api/student/complaints",
        headers=auth_headers(s2_token),
        data={
            "title": "Confidential grading concern",
            "main_category": "Department",
            "subcategory": "Faculty-related concerns",
            "description": "Internal grading discrepancy needs confidential review.",
            "location": "CE Dept",
            "share_identity": "false",
        },
    )
    assert conf_resp.status_code == 201
    conf_id = conf_resp.json()["id"]
    # Super admin can view it, staff CANNOT
    assert client.get(f"/api/complaints/{conf_id}", headers=auth_headers(admin_token)).json()["is_confidential"] is True
    assert client.get(f"/api/complaints/{conf_id}", headers=auth_headers(st1_token)).status_code == 404

    # Notifications exist for student
    notifs = client.get("/api/notifications", headers=auth_headers(s1_token))
    assert notifs.status_code == 200
    assert notifs.json()["unread_count"] >= 1
    assert client.get("/api/admin/complaints/export", headers=auth_headers(admin_token)).status_code == 200
    csv_text = client.get("/api/admin/complaints/export", headers=auth_headers(admin_token)).text
    assert "Anonymous / Identity Protected" in csv_text
