import os
import hmac
from functools import wraps

import click
from flask import Blueprint, abort, current_app, redirect, render_template, request, session, url_for
from flask.cli import with_appcontext
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.security import check_password_hash, generate_password_hash

from . import db

auth = Blueprint("auth", __name__, url_prefix="/admin")
limiter = Limiter(key_func=get_remote_address)
dummy = generate_password_hash(os.urandom(32).hex())


@click.command("create-admin")
@with_appcontext
def create_admin():
    username = (os.getenv("ADMIN_USERNAME") or click.prompt("Username")).strip()
    password = os.getenv("ADMIN_PASSWORD") or click.prompt(
        "Password", hide_input=True, confirmation_prompt=True)
    if not 1 <= len(username) <= 64 or not 12 <= len(password) <= 256:
        raise click.ClickException("Use 1-64 username characters and 12-256 password characters.")
    if db.one("SELECT 1 FROM admins WHERE username=?", (username,)):
        raise click.ClickException("Username already exists")
    db.execute("INSERT INTO admins VALUES(?,?)", (username, generate_password_hash(password)))
    click.echo("Administrator created")


def protected(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("admin") or not db.one(
                "SELECT 1 FROM admins WHERE username=?", (session["admin"],)):
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)
    return wrapper


@auth.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    if request.method == "POST":
        if current_app.config.get("DATABASE_URL"):
            # Shared across function instances. Do not store visitor IP addresses.
            client = hmac.digest(current_app.secret_key.encode(),
                                 (request.remote_addr or "unknown").encode(), "sha256").hex()
            with db.db_connection(write=True) as conn:
                conn.execute("DELETE FROM login_limits WHERE expires <= CURRENT_TIMESTAMP")
                count = conn.execute("""INSERT INTO login_limits(client, hits, expires)
                    VALUES(?, 1, CURRENT_TIMESTAMP + INTERVAL '1 minute')
                    ON CONFLICT(client) DO UPDATE SET hits=login_limits.hits+1
                    RETURNING hits""", (client,)).fetchone()["hits"]
            if count > 5:
                abort(429)
        user = db.one("SELECT * FROM admins WHERE username=?",
                      (request.form.get("username", "").strip(),))
        password = request.form.get("password", "")
        if len(password) <= 256 and check_password_hash(
                user["password_hash"] if user else dummy, password) and user:
            session.clear()
            session.permanent = True
            session["admin"] = user["username"]
            return redirect(url_for("admin.dashboard"))
        return render_template("admin/login.html", error="اسم المستخدم أو كلمة المرور غير صحيحة"), 401
    return render_template("admin/login.html")


@auth.post("/logout")
@protected
def logout():
    session.clear()
    return redirect(url_for("auth.login"))
