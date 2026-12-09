import io
from datetime import date, timedelta


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _login(client, email: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.get_json()
    return res.get_json()["access_token"]


def test_health_check(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "ok"
    assert data["backend"] == "connected"
    assert data["database"] == "connected"


def test_registration_security_and_auth_flow(client):
    # Prevent self-assigning admin role
    res_admin = client.post(
        "/api/auth/register",
        json={
            "full_name": "Sneaky User",
            "email": "sneaky@college.edu",
            "password": "Password123!",
            "role": "admin",
        },
    )
    assert res_admin.status_code == 403

    # Valid student registration
    res = client.post(
        "/api/auth/register",
        json={
            "full_name": "Aarav Sharma",
            "email": "aarav@college.edu",
            "password": "Password123!",
            "department": "CSE",
            "academic_year": "2nd Year",
        },
    )
    assert res.status_code == 201
    token = res.get_json()["access_token"]

    # Duplicate email fails
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Aarav Duplicate",
            "email": "aarav@college.edu",
            "password": "Password123!",
        },
    )
    assert dup.status_code == 409

    # Invalid login fails
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "aarav@college.edu", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Logout revokes token
    out = client.post("/api/auth/logout", headers=_auth_header(token))
    assert out.status_code == 200
    me_after = client.get("/api/auth/me", headers=_auth_header(token))
    assert me_after.status_code == 401


def test_end_to_end_student_club_head_and_admin_workflows(client, seeded_entities):
    admin_token = _login(client, seeded_entities["admin_email"], "AdminPass123!")
    head_token = _login(client, seeded_entities["head_email"], "HeadPass123!")
    head2_token = _login(client, seeded_entities["head2_email"], "HeadPass123!")

    # Admin creates approved club assigned to head1
    future = (date.today() + timedelta(days=30)).isoformat()
    past = (date.today() - timedelta(days=2)).isoformat()
    club_res = client.post(
        "/api/clubs",
        headers=_auth_header(admin_token),
        json={
            "name": "AI & Coding Club",
            "category": "AI/ML",
            "description": "Campus AI & full-stack engineering collective.",
            "interests": ["Artificial Intelligence", "Coding"],
            "club_head_id": seeded_entities["head_profile_id"],
            "department_eligibility": ["CSE", "ECE"],
            "academic_eligibility": ["All"],
            "expected_hours_per_week": 4,
            "application_deadline": future,
            "requirements": [
                {"skill_name": "Python", "required_proficiency": "Intermediate", "weight_importance": 1.5},
                {"skill_name": "SQL", "required_proficiency": "Beginner", "weight_importance": 1.0},
                {"skill_name": "Git", "required_proficiency": "Beginner", "weight_importance": 1.0},
                {"skill_name": "Machine Learning", "required_proficiency": "Beginner", "weight_importance": 1.2},
            ],
        },
    )
    assert club_res.status_code == 201
    club_id = club_res.get_json()["club"]["id"]

    # Head2 cannot edit Head1's club
    forbidden_edit = client.put(
        f"/api/clubs/{club_id}",
        headers=_auth_header(head2_token),
        json={"description": "Hijacked description"},
    )
    assert forbidden_edit.status_code == 403

    # Head1 creates open position (1 slot) and an expired position
    pos_res = client.post(
        "/api/positions",
        headers=_auth_header(head_token),
        json={
            "club_id": club_id,
            "title": "ML Developer",
            "description": "Work on student recommendation models.",
            "required_skills": ["Python", "SQL", "Machine Learning"],
            "total_slots": 1,
            "application_deadline": future,
        },
    )
    assert pos_res.status_code == 201
    pos_id = pos_res.get_json()["position"]["id"]

    expired_pos_res = client.post(
        "/api/positions",
        headers=_auth_header(head_token),
        json={
            "club_id": club_id,
            "title": "Expired Role",
            "description": "Deadline already passed.",
            "total_slots": 2,
            "application_deadline": past,
        },
    )
    assert expired_pos_res.status_code == 201
    expired_pos_id = expired_pos_res.get_json()["position"]["id"]

    # Admin publishes a workshop opportunity matching Git / ML
    opp_res = client.post(
        "/api/opportunities",
        headers=_auth_header(admin_token),
        json={
            "title": "Git & ML Bootcamp",
            "description": "Hands-on workshop on Git workflows and scikit-learn.",
            "organizer": "Campus Tech Center",
            "category": "Workshops",
            "start_date": future,
            "end_date": future,
            "registration_deadline": future,
            "required_skills": ["Git", "Machine Learning"],
            "mode": "Offline",
            "location": "Auditorium A",
        },
    )
    assert opp_res.status_code == 201
    opp_id = opp_res.get_json()["opportunity"]["id"]

    # Register student, complete profile, add Python + SQL skills
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Priya Nair",
            "email": "priya@college.edu",
            "password": "Password123!",
            "department": "CSE",
            "academic_year": "2nd Year",
        },
    )
    stu_token = reg.get_json()["access_token"]

    prof_upd = client.put(
        "/api/students/profile",
        headers=_auth_header(stu_token),
        json={
            "college": "NIT Campus",
            "interests": ["Artificial Intelligence", "Coding"],
            "weekly_availability_hours": 6,
            "github_url": "https://github.com/priya",
            "projects": [{"title": "Flask API", "description": "Built REST service"}],
        },
    )
    assert prof_upd.status_code == 200
    assert prof_upd.get_json()["profile"]["completion_percentage"] >= 60

    client.post(
        "/api/students/skills",
        headers=_auth_header(stu_token),
        json={"skill_name": "Python", "proficiency": "Intermediate"},
    )
    client.post(
        "/api/students/skills",
        headers=_auth_header(stu_token),
        json={"skill_name": "SQL", "proficiency": "Beginner"},
    )

    # Reject invalid spoofed PDF upload
    bad_upload = client.post(
        "/api/certificates",
        headers=_auth_header(stu_token),
        data={
            "title": "Fake Cert",
            "issuing_organization": "Org",
            "related_skill": "Python",
            "issue_date": "2026-01-15",
            "file": (io.BytesIO(b"not actually a pdf"), "fake.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert bad_upload.status_code == 400

    # Valid PDF upload + Admin verification
    good_upload = client.post(
        "/api/certificates",
        headers=_auth_header(stu_token),
        data={
            "title": "Python Bootcamp Certificate",
            "issuing_organization": "Coursera",
            "related_skill": "Python",
            "issue_date": "2026-01-15",
            "file": (io.BytesIO(b"%PDF-1.4\n%test pdf content"), "python_cert.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert good_upload.status_code == 201
    cert_id = good_upload.get_json()["certificate"]["id"]

    verify_res = client.patch(
        f"/api/certificates/{cert_id}/review",
        headers=_auth_header(admin_token),
        json={"status": "Verified", "review_notes": "Valid credential"},
    )
    assert verify_res.status_code == 200
    assert verify_res.get_json()["certificate"]["verification_status"] == "Verified"

    # Recommendations & Skill Gap Analysis
    rec_res = client.get("/api/recommendations", headers=_auth_header(stu_token))
    assert rec_res.status_code == 200
    recs = rec_res.get_json()["recommendations"]
    assert len(recs) == 1
    assert recs[0]["is_eligible"] is True
    assert recs[0]["match_percentage"] >= 60
    assert "Python" in [s["skill_name"] for s in recs[0]["matching_skills"]]
    assert "Git" in [s["skill_name"] for s in recs[0]["missing_skills"]]

    gap_res = client.get(f"/api/clubs/{club_id}/skill-gap", headers=_auth_header(stu_token))
    assert gap_res.status_code == 200
    gap = gap_res.get_json()["skill_gap"]
    assert len(gap["available_skills"]) == 2
    assert len(gap["missing_skills"]) == 2
    assert any(w["id"] == opp_id for w in gap["suggested_workshops"])

    # Cannot apply to expired position
    exp_apply = client.post(
        "/api/applications",
        headers=_auth_header(stu_token),
        json={"position_id": expired_pos_id, "short_introduction": "I want to join this expired role."},
    )
    assert exp_apply.status_code == 400

    # Apply to open position + duplicate blocked
    app_res = client.post(
        "/api/applications",
        headers=_auth_header(stu_token),
        json={"position_id": pos_id, "short_introduction": "Excited to contribute Python and SQL skills!"},
    )
    assert app_res.status_code == 201
    app_id = app_res.get_json()["application"]["id"]

    dup_apply = client.post(
        "/api/applications",
        headers=_auth_header(stu_token),
        json={"position_id": pos_id, "short_introduction": "Applying again."},
    )
    assert dup_apply.status_code == 409

    # Club Head shortlists then selects student -> position becomes Filled
    shortlist_res = client.patch(
        f"/api/applications/{app_id}/status",
        headers=_auth_header(head_token),
        json={"status": "Shortlisted", "internal_comments": "Strong Python base", "rating": 5},
    )
    assert shortlist_res.status_code == 200

    select_res = client.patch(
        f"/api/applications/{app_id}/status",
        headers=_auth_header(head_token),
        json={"status": "Selected", "internal_comments": "Welcome aboard!"},
    )
    assert select_res.status_code == 200

    club_after = client.get(f"/api/clubs/{club_id}").get_json()["club"]
    pos_after = [p for p in club_after["positions"] if p["id"] == pos_id][0]
    assert pos_after["status"] == "Filled"
    assert pos_after["filled_slots"] == 1

    # Student bookmark opportunity & check notifications
    save_res = client.post(f"/api/opportunities/{opp_id}/save", headers=_auth_header(stu_token))
    assert save_res.status_code == 201
    assert save_res.get_json()["is_saved"] is True

    notif_res = client.get("/api/notifications", headers=_auth_header(stu_token))
    assert notif_res.status_code == 200
    assert notif_res.get_json()["unread_count"] >= 2

    # Admin analytics dashboard
    dash_res = client.get("/api/admin/dashboard", headers=_auth_header(admin_token))
    assert dash_res.status_code == 200
    assert dash_res.get_json()["summary"]["total_applications"] == 1
    assert dash_res.get_json()["summary"]["selection_rate_percentage"] == 100.0

    # Club Head overview & applicant list
    my_clubs_res = client.get("/api/clubs/my", headers=_auth_header(head_token))
    assert my_clubs_res.status_code == 200
    assert my_clubs_res.get_json()["stats"]["selected_applications"] == 1

    club_apps_res = client.get(f"/api/applications/club/{club_id}", headers=_auth_header(head_token))
    assert club_apps_res.status_code == 200
    assert len(club_apps_res.get_json()["applications"]) == 1

    # Reports & Admin resolution + Audit logs + Public stats
    rep_res = client.post(
        "/api/reports",
        headers=_auth_header(stu_token),
        json={
            "report_type": "platform_suggestion",
            "subject": "Dark theme looks great",
            "description": "Love the skill gap breakdown feature!",
        },
    )
    assert rep_res.status_code == 201
    rep_id = rep_res.get_json()["report"]["id"]

    res_rep = client.patch(
        f"/api/admin/reports/{rep_id}",
        headers=_auth_header(admin_token),
        json={"status": "Resolved", "resolution_notes": "Thank you!"},
    )
    assert res_rep.status_code == 200
    assert res_rep.get_json()["report"]["status"] == "Resolved"

    logs_res = client.get("/api/admin/audit-logs", headers=_auth_header(admin_token))
    assert logs_res.status_code == 200
    assert len(logs_res.get_json()["audit_logs"]) >= 3

    pub_stats = client.get("/api/public/stats")
    assert pub_stats.status_code == 200
    assert pub_stats.get_json()["clubs_count"] == 1

    # Password reset workflow
    forgot = client.post("/api/auth/forgot-password", json={"email": "priya@college.edu"})
    assert forgot.status_code == 200
    reset_tok = forgot.get_json().get("dev_reset_token")
    assert reset_tok
    reset = client.post(
        "/api/auth/reset-password",
        json={"token": reset_tok, "new_password": "NewPassword456!"},
    )
    assert reset.status_code == 200
    new_login = _login(client, "priya@college.edu", "NewPassword456!")
    assert new_login


def test_manual_club_leader_email_notification(app, client, seeded_entities):
    admin_token = _login(client, seeded_entities["admin_email"], "AdminPass123!")
    future = (date.today() + timedelta(days=20)).isoformat()

    # Admin creates Dance Club with manually entered leader email
    club_res = client.post(
        "/api/clubs",
        headers=_auth_header(admin_token),
        json={
            "name": "Campus Dance Crew",
            "category": "Dance",
            "description": "Contemporary and hip-hop campus dance crew.",
            "leader_name": "Ananya Rao",
            "leader_email": "dance.leader@college.edu",
            "application_deadline": future,
        },
    )
    assert club_res.status_code == 201
    club_data = club_res.get_json()["club"]
    assert club_data["leader_email"] == "dance.leader@college.edu"
    club_id = club_data["id"]

    pos_res = client.post(
        "/api/positions",
        headers=_auth_header(admin_token),
        json={
            "club_id": club_id,
            "title": "Choreographer",
            "description": "Lead dance routines.",
            "total_slots": 2,
            "application_deadline": future,
        },
    )
    assert pos_res.status_code == 201
    pos_id = pos_res.get_json()["position"]["id"]

    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Sani Student",
            "email": "sani.dance@college.edu",
            "password": "Password123!",
        },
    )
    stu_token = reg.get_json()["access_token"]

    apply_res = client.post(
        "/api/applications",
        headers=_auth_header(stu_token),
        json={
            "position_id": pos_id,
            "short_introduction": "I have 4 years of contemporary and hip-hop experience.",
        },
    )
    assert apply_res.status_code == 201
    assert apply_res.get_json()["leader_email_sent"] is True

    sent_emails = app.config.get("SENT_TEST_EMAILS", [])
    assert any(
        m["to"] == "dance.leader@college.edu" and "Sani Student" in m["subject"]
        for m in sent_emails
    )
    assert any(m["to"] == "sani.dance@college.edu" and "Welcome" in m["subject"] for m in sent_emails)


def test_architecture_craft_opportunity_recommendations_and_student_email(app, client, seeded_entities):
    admin_token = _login(client, seeded_entities["admin_email"], "AdminPass123!")
    future = (date.today() + timedelta(days=20)).isoformat()

    opp_res = client.post(
        "/api/opportunities",
        headers=_auth_header(admin_token),
        json={
            "title": "National Stage & Craft Design Exhibition",
            "organizer": "Regional Arts Council",
            "category": "Architecture & Stage Design",
            "description": "Design stage crafts and backdrops for professional dancers outside campus.",
            "start_date": future,
            "end_date": future,
            "registration_deadline": future,
            "eligibility": "Architecture & Design students",
            "required_skills": ["Architecture", "Design & Crafts", "Stage Design"],
            "mode": "Offline",
            "location": "City Convention Hall",
        },
    )
    assert opp_res.status_code == 201
    opp_id = opp_res.get_json()["opportunity"]["id"]

    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Kiran Arch",
            "email": "kiran.arch@college.edu",
            "password": "Password123!",
            "department": "Architecture",
        },
    )
    stu_token = reg.get_json()["access_token"]

    skill_res = client.post(
        "/api/students/skills",
        headers=_auth_header(stu_token),
        json={
            "skill_name": "Design and craft",
            "category": "Design & Craft",
            "proficiency": "Intermediate",
        },
    )
    assert skill_res.status_code == 201
    assert skill_res.get_json()["matched_opportunities_count"] >= 1
    assert skill_res.get_json()["opportunities_email_sent"] is True

    rec_opps = client.get("/api/opportunities/recommended", headers=_auth_header(stu_token))
    assert rec_opps.status_code == 200
    items = rec_opps.get_json()["recommended_opportunities"]
    assert any(o["id"] == opp_id for o in items)

    interest_res = client.post(
        f"/api/opportunities/{opp_id}/interest", headers=_auth_header(stu_token)
    )
    assert interest_res.status_code == 200
    assert interest_res.get_json()["email_sent"] is True

    sent_emails = app.config.get("SENT_TEST_EMAILS", [])
    assert any(
        m["to"] == "kiran.arch@college.edu" and "Stage & Craft" in m["body_text"]
        for m in sent_emails
    )


def test_community_login_history_and_peer_activity(app, client, seeded_entities):
    from datetime import datetime, timedelta, timezone
    from app.extensions import db
    from app.models import Club, ClubPosition, LoginHistory, User

    admin_token = _login(client, seeded_entities["admin_email"], "AdminPass123!")
    future = (date.today() + timedelta(days=20)).isoformat()

    club_res = client.post(
        "/api/clubs",
        headers=_auth_header(admin_token),
        json={
            "name": "Stage & Dance Guild",
            "category": "Dance",
            "description": "Campus dance & stage design guild.",
            "application_deadline": future,
        },
    )
    club_id = club_res.get_json()["club"]["id"]
    pos_id = client.post(
        "/api/positions",
        headers=_auth_header(admin_token),
        json={"club_id": club_id, "title": "Stage Crafter", "description": "Craft stage props", "total_slots": 3},
    ).get_json()["position"]["id"]

    # Register an old/existing user and backdate created_at
    old_reg = client.post(
        "/api/auth/register",
        json={"full_name": "Old Member", "email": "old@college.edu", "password": "Password123!", "department": "Architecture"},
    )
    old_token = old_reg.get_json()["access_token"]
    client.post(
        "/api/students/skills",
        headers=_auth_header(old_token),
        json={"skill_name": "Stage Design", "category": "Architecture & Stage", "proficiency": "Advanced"},
    )
    client.put(
        "/api/students/profile",
        headers=_auth_header(old_token),
        json={"interests": ["Dance", "Stage Design"]},
    )
    client.post(
        "/api/applications",
        headers=_auth_header(old_token),
        json={"position_id": pos_id, "short_introduction": "I design stage sets for dancers."},
    )
    _login(client, "old@college.edu", "Password123!")

    with app.app_context():
        old_u = User.query.filter_by(email="old@college.edu").first()
        old_u.created_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=5)
        db.session.commit()

    # Register a new user and check community activity
    new_reg = client.post(
        "/api/auth/register",
        json={"full_name": "New Member", "email": "new@college.edu", "password": "Password123!"},
    )
    new_token = new_reg.get_json()["access_token"]

    act = client.get("/api/community/activity?scope=old", headers=_auth_header(new_token))
    assert act.status_code == 200
    data = act.get_json()
    assert data["stats"]["new_users_logged_in_today"] >= 1
    assert len(data["users_activity"]) == 1
    old_row = data["users_activity"][0]
    assert old_row["full_name"] == "Old Member"
    assert old_row["login_count"] >= 2
    assert len(old_row["recent_logins"]) >= 2
    assert old_row["clubs_applied"][0]["club_name"] == "Stage & Dance Guild"
    assert old_row["skills"][0]["skill_name"] == "Stage Design"
    assert "Dance" in old_row["interests"]
    assert "email" not in old_row

    # Public /history view also loads safely without exposing private fields
    pub_act = client.get("/api/community/activity")
    assert pub_act.status_code == 200
    assert pub_act.get_json()["stats"]["total_registered_students"] >= 2


def test_interest_based_expert_skill_gaps_and_completion(client, seeded_entities):
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Dancer Student",
            "email": "dancer@college.edu",
            "password": "Password123!",
        },
    )
    stu_token = reg.get_json()["access_token"]

    # Student enters Dance interest ONLY
    client.put(
        "/api/students/profile",
        headers=_auth_header(stu_token),
        json={"interests": ["Dance"], "preferred_categories": ["Dance"]},
    )

    gaps_res = client.get("/api/students/skill-gaps/my", headers=_auth_header(stu_token))
    assert gaps_res.status_code == 200
    report = gaps_res.get_json()["skill_gap_report"]
    assert report["matched_domains"] == ["Dance"]
    gap_names = [g["skill_name"] for g in report["remaining_gaps"]]
    assert "Choreography" in gap_names
    assert "Python" not in gap_names  # Unrelated domain skills excluded

    # Student marks Choreography completed during club journey
    done_res = client.post(
        "/api/students/skill-gaps/complete",
        headers=_auth_header(stu_token),
        json={"skill_name": "Choreography", "domain": "Dance", "notes": "Mastered in club"},
    )
    assert done_res.status_code == 200
    updated_report = done_res.get_json()["skill_gap_report"]
    assert all(g["skill_name"] != "Choreography" for g in updated_report["remaining_gaps"])
    assert any(c["skill_name"] == "Choreography" for c in updated_report["completed_gaps"])
    progress_id = updated_report["completed_gaps"][0]["progress_id"]

    # Reopen works cleanly
    reopen_res = client.delete(
        f"/api/students/skill-gaps/complete/{progress_id}",
        headers=_auth_header(stu_token),
    )
    assert reopen_res.status_code == 200
    assert any(
        g["skill_name"] == "Choreography"
        for g in reopen_res.get_json()["skill_gap_report"]["remaining_gaps"]
    )


def test_database_url_ssl_normalization_and_wsgi_entrypoint(monkeypatch):
    from config import _build_engine_options, _split_database_url_and_ssl
    import wsgi

    cleaned, ssl_on, ssl_ca = _split_database_url_and_ssl(
        "mysql://user:pass@db.example.com:25060/club_connect?ssl-mode=REQUIRED&charset=utf8mb4"
    )
    assert cleaned == "mysql+pymysql://user:pass@db.example.com:25060/club_connect?charset=utf8mb4"
    assert ssl_on is True
    assert ssl_ca is None

    monkeypatch.delenv("MYSQL_SSL_CA", raising=False)
    monkeypatch.delenv("MYSQL_SSL", raising=False)
    opts = _build_engine_options(cleaned, ssl_on, ssl_ca)
    assert opts["connect_args"] == {"ssl": {"check_hostname": False}}

    monkeypatch.setenv("MYSQL_SSL", "true")
    opts_env = _build_engine_options("mysql+pymysql://u:p@h:3306/db")
    assert opts_env["connect_args"] == {"ssl": {"check_hostname": False}}

    pg_clean, pg_ssl, _ = _split_database_url_and_ssl(
        "postgresql://user:pass@ep-demo.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert pg_clean == "postgresql+pg8000://user:pass@ep-demo.aws.neon.tech/neondb"
    assert pg_ssl is True
    pg_opts = _build_engine_options(pg_clean, pg_ssl, None)
    assert "ssl_context" in pg_opts["connect_args"]

    supa_clean, supa_ssl, _ = _split_database_url_and_ssl(
        "postgres://postgres.projref:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require&supa=base-pooler.x&pgbouncer=true"
    )
    assert supa_clean == "postgresql+pg8000://postgres.projref:secret@aws-0-ap-south-1.pooler.supabase.com:6543/postgres"
    assert supa_ssl is True
    supa_opts = _build_engine_options(supa_clean, supa_ssl, None, uses_pooler=True)
    assert "ssl_context" in supa_opts["connect_args"]
    assert supa_opts["poolclass"].__name__ == "NullPool"

    assert wsgi.app is not None
    wsgi_client = wsgi.app.test_client()
    docs_res = wsgi_client.get("/api/docs")
    assert docs_res.status_code == 200
    assert "Club Connect REST API" in docs_res.get_json()["name"]
