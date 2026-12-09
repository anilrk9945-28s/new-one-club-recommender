import os
import re
import tempfile
from flask import Flask, jsonify
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.exceptions import HTTPException, RequestEntityTooLarge
from config import Config
from app.extensions import cors, db, jwt, migrate
from app.models import RevokedToken
from app.routes import register_blueprints
from app.utils.errors import db_error_response


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    try:
        os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    except OSError:
        fallback_dir = os.path.join(tempfile.gettempdir(), "club_connect_uploads")
        os.makedirs(fallback_dir, exist_ok=True)
        app.config["UPLOAD_FOLDER"] = fallback_dir

    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)

    if app.config.get("ENV") == "production" and not app.config.get("TESTING"):
        if "dev-only-change" in (app.config.get("SECRET_KEY") or ""):
            app.logger.warning("SECRET_KEY is using the development default; set SECRET_KEY in environment variables.")
        if "dev-only-change" in (app.config.get("JWT_SECRET_KEY") or ""):
            app.logger.warning("JWT_SECRET_KEY is using the development default; set JWT_SECRET_KEY in environment variables.")

    origins: list = list(app.config.get("CORS_ORIGINS", []))
    if app.config.get("ALLOW_VERCEL_PREVIEWS", True):
        origins.append(re.compile(r"^https://.*\.vercel\.app$"))
    cors.init_app(
        app,
        resources={r"/api/*": {"origins": origins or ["*"]}},
        supports_credentials=True,
    )

    @jwt.token_in_blocklist_loader
    def check_if_token_revoked(_jwt_header, jwt_payload: dict) -> bool:
        jti = jwt_payload.get("jti")
        if not jti:
            return False
        return RevokedToken.query.filter_by(jti=jti).first() is not None

    @jwt.expired_token_loader
    def expired_token_callback(_jwt_header, _jwt_payload):
        return jsonify({"error": "Session expired. Please log in again.", "code": "TOKEN_EXPIRED"}), 401

    @jwt.invalid_token_loader
    def invalid_token_callback(_err):
        return jsonify({"error": "Invalid authentication token.", "code": "INVALID_TOKEN"}), 401

    @jwt.unauthorized_loader
    def missing_token_callback(_err):
        return jsonify({"error": "Authentication required.", "code": "UNAUTHORIZED"}), 401

    @jwt.revoked_token_loader
    def revoked_token_callback(_jwt_header, _jwt_payload):
        return jsonify({"error": "Token has been revoked.", "code": "TOKEN_REVOKED"}), 401

    register_blueprints(app)

    @app.get("/")
    def index():
        return jsonify(
            {
                "name": "Club Connect API",
                "status": "running",
                "health": "/api/health",
                "docs": "/api/docs",
            }
        ), 200

    from app.cli import register_cli_commands, seed_catalog_data

    register_cli_commands(app)

    @app.before_request
    def _auto_init_database_once():
        if app.config.get("AUTO_INIT_DB") and not app.extensions.get("cc_db_initialized"):
            try:
                db.create_all()
                seed_catalog_data()
                app.extensions["cc_db_initialized"] = True
            except Exception:
                pass

    @app.errorhandler(RequestEntityTooLarge)
    def handle_file_too_large(_err):
        max_mb = app.config.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024) // (1024 * 1024)
        return jsonify({"error": f"Uploaded file exceeds the {max_mb}MB limit."}), 413

    @app.errorhandler(SQLAlchemyError)
    def handle_sqlalchemy_error(err: SQLAlchemyError):
        db.session.rollback()
        return db_error_response(err)

    @app.errorhandler(HTTPException)
    def handle_http_exception(err: HTTPException):
        return jsonify({"error": err.description or err.name}), err.code or 500

    @app.errorhandler(Exception)
    def handle_unexpected_error(_err):
        return jsonify({"error": "An unexpected internal error occurred."}), 500

    return app
