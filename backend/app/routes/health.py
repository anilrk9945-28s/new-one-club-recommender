import re
from datetime import date, datetime, timedelta, timezone
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from sqlalchemy import text
from app.extensions import db
from app.models import Club, ClubPosition, Opportunity, Report, User
from app.services.email_service import send_email
from app.services.notification_service import notify_admins

health_bp = Blueprint("health", __name__)


@health_bp.get("/health")
def health_check():
    db_ok = False
    db_error = None
    db_configured = bool(current_app.config.get("DATABASE_CONFIGURED"))
    try:
        db.session.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        if not db_configured:
            db_error = (
                "No cloud database configured. In Vercel Dashboard, connect Neon under Storage "
                "or set DATABASE_URL in Settings -> Environment Variables, then Redeploy."
            )
        else:
            raw_msg = str(getattr(exc, "orig", exc))
            safe_msg = re.sub(r"://[^:]+:[^@]+@", "://***:***@", raw_msg)
            safe_msg = safe_msg.split("Background on this error")[0].strip()
            db_error = f"{type(exc).__name__}: {safe_msg[:220]}"

    status_code = 200 if db_ok else 503
    payload = {
        "status": "ok" if db_ok else "degraded",
        "backend": "connected",
        "database": "connected" if db_ok else "disconnected",
        "database_configured": db_configured,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    if db_error:
        payload["detail"] = db_error
    return jsonify(payload), status_code


@health_bp.get("/public/stats")
def public_stats():
    today = date.today()
    clubs_count = Club.query.filter_by(approval_status="Approved").count()
    open_positions = ClubPosition.query.filter_by(status="Open").count()
    active_opportunities = Opportunity.query.filter(
        Opportunity.is_approved.is_(True),
        Opportunity.registration_deadline >= today,
    ).count()
    students_count = User.query.filter_by(role="student", is_active=True).count()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff_24h = now - timedelta(hours=24)
    cutoff_7d = now - timedelta(days=7)
    new_users_logged_in_today = User.query.filter(
        User.role == "student",
        User.is_active.is_(True),
        User.created_at >= cutoff_7d,
        User.last_login_at >= cutoff_24h,
    ).count()
    support_email = (
        current_app.config.get("MAIL_DEFAULT_SENDER")
        or current_app.config.get("MAIL_USERNAME")
        or "support@clubconnect.campus"
    )
    return jsonify(
        {
            "clubs_count": clubs_count,
            "open_positions_count": open_positions,
            "active_opportunities_count": active_opportunities,
            "students_count": students_count,
            "new_users_logged_in_today": new_users_logged_in_today,
            "support_email": support_email,
        }
    ), 200


@health_bp.post("/contact")
def submit_contact_message():
    payload = request.get_json(silent=True) or {}
    subject = (payload.get("subject") or "").strip()
    description = (payload.get("description") or payload.get("message") or "").strip()
    sender_name = (payload.get("name") or "").strip()
    sender_email = (payload.get("email") or "").strip()

    if len(subject) < 3 or len(description) < 5:
        return jsonify({"error": "Subject and message (min 5 chars) are required"}), 400

    current_user = None
    try:
        verify_jwt_in_request(optional=True)
        ident = get_jwt_identity()
        if ident:
            current_user = User.query.get(int(ident))
    except Exception:
        current_user = None

    if current_user:
        sender_name = sender_name or current_user.full_name
        sender_email = sender_email or current_user.email
        report = Report(
            reporter_id=current_user.id,
            report_type="platform_suggestion",
            subject=subject[:200],
            description=description,
            status="Open",
        )
        db.session.add(report)
        db.session.flush()
        notify_admins(
            title=f"Contact Inquiry: {subject[:120]}",
            message=f"From {sender_name} ({sender_email}): {description[:180]}",
            notif_type="reported_content",
            related_entity_type="report",
            related_entity_id=report.id,
        )
        db.session.commit()

    support_email = (
        current_app.config.get("MAIL_DEFAULT_SENDER")
        or current_app.config.get("MAIL_USERNAME")
        or ""
    ).strip()
    email_sent, email_status = (False, "No support email configured")
    if support_email:
        email_sent, email_status = send_email(
            support_email,
            f"[Club Connect Contact] {subject}",
            (
                f"New message from Club Connect Contact page:\n\n"
                f"From: {sender_name or 'Visitor'} ({sender_email or 'No email provided'})\n"
                f"Subject: {subject}\n\n"
                f"Message:\n{description}\n"
            ),
        )

    return jsonify(
        {
            "message": "Your message has been submitted.",
            "saved_to_reports": bool(current_user),
            "email_sent": email_sent,
            "email_status": email_status,
        }
    ), 201


@health_bp.get("/docs")
def api_docs():
    return jsonify(
        {
            "name": "Club Connect REST API",
            "version": "1.0.0",
            "endpoints": {
                "health": ["GET /api/health", "GET /api/public/stats"],
                "auth": [
                    "POST /api/auth/register",
                    "POST /api/auth/login",
                    "POST /api/auth/logout",
                    "GET /api/auth/me",
                    "POST /api/auth/forgot-password",
                    "POST /api/auth/reset-password",
                ],
                "students": [
                    "GET /api/students/profile",
                    "PUT /api/students/profile",
                    "GET /api/students",
                    "POST /api/students/skills",
                    "GET /api/students/skills",
                    "DELETE /api/students/skills/<id>",
                ],
                "certificates": [
                    "POST /api/certificates",
                    "GET /api/certificates",
                    "GET /api/certificates/<id>/file",
                    "PATCH /api/certificates/<id>/review",
                ],
                "clubs": [
                    "GET /api/clubs",
                    "GET /api/clubs/<id>",
                    "POST /api/clubs",
                    "PUT /api/clubs/<id>",
                    "GET /api/clubs/<id>/skill-gap",
                ],
                "recommendations": [
                    "GET /api/recommendations",
                    "GET /api/recommendations/<club_id>",
                    "POST /api/recommendations/feedback",
                ],
                "positions": [
                    "GET /api/positions",
                    "POST /api/positions",
                    "PUT /api/positions/<id>",
                    "DELETE /api/positions/<id>",
                ],
                "applications": [
                    "POST /api/applications",
                    "GET /api/applications/my",
                    "GET /api/applications/club/<club_id>",
                    "GET /api/applications/<id>",
                    "PATCH /api/applications/<id>/status",
                ],
                "opportunities": [
                    "GET /api/opportunities",
                    "POST /api/opportunities",
                    "PUT /api/opportunities/<id>",
                    "DELETE /api/opportunities/<id>",
                    "POST /api/opportunities/<id>/save",
                    "GET /api/opportunities/saved",
                ],
                "notifications": [
                    "GET /api/notifications",
                    "PATCH /api/notifications/<id>/read",
                    "PATCH /api/notifications/read-all",
                ],
                "admin": [
                    "GET /api/admin/dashboard",
                    "GET /api/admin/users",
                    "PATCH /api/admin/users/<id>",
                    "PATCH /api/admin/clubs/<id>/approve",
                    "GET /api/admin/reports",
                    "PATCH /api/admin/reports/<id>",
                    "GET /api/admin/audit-logs",
                ],
            },
        }
    ), 200
