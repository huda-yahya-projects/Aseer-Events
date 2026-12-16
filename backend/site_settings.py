"""One versioned home page configuration, independent from event records."""
from contextlib import ExitStack
from pathlib import Path

import psycopg
from flask import current_app, flash, redirect, render_template, request, url_for

from . import db
from .hero_media import save_background

SCHEMA = Path(__file__).with_suffix(".sql")
DEFAULTS = dict(
    revision=0, title="عسير، حيث تبدأ التجربة",
    intro="اكتشف جمال الطبيعة والثقافة والتجارب السياحية في عسير",
    button="استكشف عسير", kind="video", image_url=None,
    video_url="/static/videos/aseer.mp4", poster_url="/static/images/video-poster.jpg",
)
LIMITS = {"title":48, "intro":120, "button":26}


def read_settings():
    try:
        return db.one("SELECT * FROM site_settings WHERE id=1") or DEFAULTS.copy()
    except psycopg.errors.UndefinedTable:
        # A rolling deployment may briefly serve the old database schema.
        return DEFAULTS.copy()


def store(settings):
    revision = settings["revision"]
    with db.db_connection(write=True) as conn:
        if revision == 0:
            cursor = conn.execute("""INSERT INTO site_settings
                (id,revision,title,intro,button,kind,image_url,video_url,poster_url)
                VALUES(1,1,:title,:intro,:button,:kind,:image_url,:video_url,:poster_url)
                ON CONFLICT(id) DO NOTHING""", settings)
        else:
            cursor = conn.execute("""UPDATE site_settings SET revision=revision+1,
                title=:title,intro=:intro,button=:button,kind=:kind,
                image_url=:image_url,video_url=:video_url,poster_url=:poster_url
                WHERE id=1 AND revision=:revision""", settings)
        if cursor.rowcount != 1:
            raise ValueError("تغيّرت الإعدادات في جلسة أخرى. أعد تحميل الصفحة.")


def settings_page():
    saved = read_settings()
    draft = saved.copy()
    error = None
    if request.method == "POST":
        try:
            if request.form.get("revision", type=int) != saved["revision"]:
                raise ValueError("تغيّرت الإعدادات في جلسة أخرى. أعد تحميل الصفحة.")
            for field, limit in LIMITS.items():
                value = request.form.get(field, "").strip()
                if not 1 <= len(value) <= limit or any(ord(c)<32 for c in value):
                    raise ValueError("أكمل حقول النص ضمن الأطوال المحددة دون أسطر إضافية.")
                draft[field] = value
            kind = request.form.get("kind")
            if kind not in ("image", "video"):
                raise ValueError("اختر نوع الخلفية.")
            draft["kind"] = kind
            file = request.files.get("background")
            with ExitStack() as rollback:
                candidate = draft.copy()
                if file and file.filename:
                    candidate.update(save_background(file, kind, rollback))
                if kind == "image" and not candidate["image_url"]:
                    raise ValueError("اختر صورة للخلفية أولًا.")
                store(candidate)
                rollback.pop_all()
            flash("حُفظت الإعدادات ونُشرت على الصفحة الرئيسية.")
            return redirect(url_for("admin.settings"))
        except ValueError as exc:
            error = str(exc) if str(exc) and not str(exc)[0].isascii() else "تحقق من الملف والنصوص."
        except (OSError, *db.DATABASE_ERRORS):
            current_app.logger.warning("Site settings update failed")
            error = "تعذّر رفع الخلفية أو حفظ الإعدادات. بقيت الإعدادات السابقة كما هي."
    return render_template("admin/settings.html", hero=draft, limits=LIMITS, error=error), 400 if error else 200
