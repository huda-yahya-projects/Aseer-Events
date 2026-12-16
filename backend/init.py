import os
import secrets
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, request
from werkzeug.middleware.proxy_fix import ProxyFix
from flask_wtf import CSRFProtect

from . import config, db, media, postgres
from .config import ROOT


def create_app(settings=None):
    if not os.getenv("VERCEL"):
        load_dotenv(ROOT / ".env")
    production = os.getenv("VERCEL") == "1" or os.getenv("ASEER_ENV") == "production"
    app = Flask(__name__, root_path=str(ROOT))
    app.config.update(
        DATABASE=config.DB_PATH, UPLOADS=config.UPLOADS,
        DATABASE_URL=postgres.runtime_url() if production else None,
        USE_CLOUDINARY=production,
        SECRET_KEY=os.getenv("SECRET_KEY") or (None if production else secrets.token_hex(32)),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=production or os.getenv("COOKIE_SECURE") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        RATELIMIT_STORAGE_URI="memory://",
    )
    app.config.update(settings or {})
    if production:
        if len(app.config["SECRET_KEY"] or "") < 32:
            raise RuntimeError("Production requires a strong SECRET_KEY (32+ characters)")
        postgres.validate_url(app.config["DATABASE_URL"] or "")
        media.credentials()
        app.config.update(DEBUG=False, RATELIMIT_ENABLED=False)
        if os.getenv("VERCEL"):
            app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    app.teardown_appcontext(postgres.close_connection)
    app.jinja_env.globals["image_url"] = media.image_url

    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if request.path.startswith("/admin") or request.path == "/":
            response.headers["Cache-Control"] = "private, no-store"
        return response

    CSRFProtect(app)
    from .auth import auth, limiter, create_admin
    from .admin import admin
    limiter.init_app(app)
    app.register_blueprint(auth)
    app.register_blueprint(admin)
    app.cli.add_command(create_admin)
    if not app.config["DATABASE_URL"]:
        with app.app_context():
            db.init_db()
            from .site_settings import SCHEMA
            db.execute(SCHEMA.read_text(encoding="utf-8"))
    return app
