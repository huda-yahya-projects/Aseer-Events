from . import media
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, url_for)
from PIL import Image, ImageOps

from . import db
from .auth import protected
from .site_settings import settings_page

admin = Blueprint("admin", __name__, url_prefix="/admin")
admin.add_url_rule("/settings", "settings", settings_page, methods=["GET", "POST"])


@admin.before_request
@protected
def require_login():
    return None


@admin.route("/")
def dashboard():
    stats = db.one("""SELECT (SELECT COUNT(*) FROM events WHERE deleted=0) events,
                    (SELECT COUNT(*) FROM cities WHERE deleted=0) cities, COUNT(*) ratings,
                    COALESCE(CAST(ROUND(AVG(rating),1) AS TEXT),'—') average FROM visible_feedback""")
    return render_template("admin/dashboard.html", stats=stats,
                           events=db.get_events()[:-6:-1],
                           reviews=db.rows("""SELECT f.*,e.name FROM visible_feedback f
                              JOIN events e ON e.id=f.event_id ORDER BY f.id DESC LIMIT 5"""))


@admin.get("/events")
def events():
    search = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    items = db.rows("""SELECT * FROM events WHERE (?='' OR category=?)
                    ORDER BY deleted,id DESC""", (category, category))
    if search:
        items = [e for e in items if search in e["name"] + " " + e["location"]]
    return render_template("admin/events.html", events=items, categories=db.categories())


def event_or_404(id):
    return db.one("SELECT * FROM events WHERE id=?", (id,)) or abort(404)


@admin.get("/events/<int:id>")
def detail(id):
    return render_template("admin/event_details.html", e=event_or_404(id), cities=db.cities())


@admin.post("/events/<int:id>/<any(archive,restore):action>")
def archive(id, action):
    event_or_404(id)
    db.execute("UPDATE events SET deleted=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
               (int(action == "archive"), id))
    flash("تم تحديث حالة الفعالية")
    return redirect(url_for("admin.events"))


def save_image(file, rollback):
    if file.stream.seek(0, 2) > 5 * 1024 * 1024:
        raise ValueError("حجم الصورة يتجاوز ٥ ميغابايت")
    file.stream.seek(0)
    try:
        with Image.open(file.stream, formats=["JPEG", "PNG", "WEBP"]) as image:
            if image.width * image.height > 16000000 or getattr(image, "is_animated", False):
                raise ValueError("اختر صورة ثابتة لا تتجاوز ١٦ مليون بكسل")
            result = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, SyntaxError, Image.DecompressionBombError):
        raise ValueError("اختر صورة صالحة بصيغة JPG أو PNG أو WebP") from None
    if current_app.config.get("USE_CLOUDINARY"):
        return media.save_cloud(result, uuid4().hex, rollback)
    folder = Path(current_app.config["UPLOADS"])
    folder.mkdir(parents=True, exist_ok=True)
    filename = uuid4().hex + ".jpg"
    target = folder / filename
    with target.open("xb") as output:
        rollback.callback(target.unlink, missing_ok=True)
        result.save(output, format="JPEG", quality=90)
    return "uploads/" + filename


@admin.route("/events/new", methods=["GET", "POST"])
@admin.route("/events/<int:id>/edit", methods=["GET", "POST"])
def edit(id=None):
    item = event_or_404(id) if id is not None else {}
    cities, categories = db.cities(), db.categories()
    error = None
    if request.method == "POST":
        limits = dict(name=150, location=200, category=80, city=80, description=5000,
                      date=100, start=32, link=2048, map_link=2048)
        data = {k: request.form.get(k, "").strip() for k in limits}
        try:
            if (not data["name"] or not data["location"] or data["city"] not in cities
                    or data["category"] not in categories or any(len(data[k]) > limits[k] for k in limits)):
                raise ValueError("راجع الاسم والمكان والمدينة والتصنيف وأطوال الحقول")
            for link in (data["link"], data["map_link"]):
                if link and link != "#":
                    parts = urlsplit(link)
                    if parts.scheme not in ("https", "http") or not parts.hostname or parts.username:
                        raise ValueError("تحقق من رابط الموقع أو الحجز")
            if data["start"]:
                data["start"] = datetime.strptime(data["start"], "%Y-%m-%dT%H:%M").isoformat() + "+03:00"
            if db.one("""SELECT id FROM events WHERE name=? AND city=? AND date=? AND id<>?""",
                      (data["name"], data["city"], data["date"], id or 0)):
                raise ValueError("الفعالية موجودة بالفعل، تحقق من الأرشيف أيضًا")
            file = request.files.get("image")
            with ExitStack() as rollback:
                data["image"] = save_image(file, rollback) if file and file.filename else item.get("image")
                if not data["image"]:
                    raise ValueError("اختر صورة للفعالية")
                if id:
                    db.execute("""UPDATE events SET name=:name,location=:location,category=:category,
                        city=:city,description=:description,date=:date,start=:start,link=:link,
                        map_link=:map_link,image=:image,updated_at=CURRENT_TIMESTAMP WHERE id=:id""",
                               dict(data, id=id))
                else:
                    id = db.execute("""INSERT INTO events
                        (name,location,category,city,description,date,start,link,map_link,image)
                        VALUES(:name,:location,:category,:city,:description,:date,:start,:link,:map_link,:image)
                        RETURNING id""", data)
                rollback.pop_all()  # Keep the new file only after the transaction commits.
            flash("تم حفظ الفعالية")
            return redirect(url_for("admin.detail", id=id))
        except db.INTEGRITY_ERRORS:
            error = "الفعالية موجودة بالفعل"
        except (OSError, *db.DATABASE_ERRORS):
            current_app.logger.error("Event save failed")
            error = "تعذّر حفظ الفعالية. تحقق من مساحة التخزين وصلاحيات الكتابة ثم أعد المحاولة."
        except ValueError as exc:
            error = str(exc) if str(exc) and not str(exc)[0].isascii() else "تحقق من التاريخ والروابط والصورة"
            item.update(data)
    return render_template("admin/event_form.html", e=item, cities=cities,
                           categories=categories, error=error), 400 if error else 200


@admin.route("/<any(cities,categories):kind>", methods=["GET","POST"])
def catalog(kind):
    # The route converter restricts table names to these two constants.
    city = kind == "cities"
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        id = request.form.get("id", type=int)
        try:
            with db.db_connection(write=True) as c:
                lock = " FOR UPDATE" if current_app.config["DATABASE_URL"] else ""
                old = c.execute(f"SELECT * FROM {kind} WHERE id=?" + lock, (id,)).fetchone()
                if id and not old:
                    abort(404)
                if request.form.get("action") == "delete" and old:
                    field, value = ("city", old["code"]) if city else ("category", old["name"])
                    if c.execute(f"SELECT 1 FROM events WHERE {field}=?", (value,)).fetchone():
                        flash("هذا الخيار مرتبط بفعالية حالية أو مؤرشفة")
                        return redirect(request.path)
                    c.execute(f"UPDATE {kind} SET deleted=1 WHERE id=?", (id,))
                elif request.form.get("action") == "restore" and old:
                    c.execute(f"UPDATE {kind} SET deleted=0 WHERE id=?", (id,))
                elif not 1 <= len(name) <= 80:
                    abort(400)
                elif old:
                    c.execute(f"UPDATE {kind} SET name=? WHERE id=?", (name,id))
                    if not city:
                        c.execute("UPDATE events SET category=? WHERE category=?", (name,old["name"]))
                elif city:
                    c.execute("INSERT INTO cities(code,name) VALUES(?,?)", (uuid4().hex,name))
                else:
                    c.execute("INSERT INTO categories(name) VALUES(?)", (name,))
            flash("تم حفظ التغييرات")
        except db.INTEGRITY_ERRORS:
            flash("الاسم مستخدم بالفعل")
        return redirect(request.path)
    return render_template("admin/cities.html" if city else "admin/categories.html",
                           items=db.rows(f"SELECT * FROM {kind} ORDER BY id"))


@admin.get("/feedback")
def feedback():
    event, rating = request.args.get("event",""), request.args.get("rating","")
    reviews = db.rows("""SELECT f.*,e.name FROM feedback f LEFT JOIN events e
        ON f.verified=1 AND e.id=f.event_id WHERE (?='' OR CAST(e.id AS TEXT)=?) AND (?='' OR CAST(f.rating AS TEXT)=?)
        ORDER BY f.id DESC""", (event,event,rating,rating))
    return render_template("admin/feedback.html", reviews=reviews,
                           events=db.rows("SELECT id,name FROM events"))


@admin.post("/feedback/<int:id>/<any(hide,show):action>")
def moderate(id,action):
    if not db.one("SELECT id FROM feedback WHERE id=? AND verified=1", (id,)):
        abort(404)
    db.execute("UPDATE feedback SET hidden=? WHERE id=?", (int(action=="hide"),id))
    flash("تم تحديث التقييم")
    return redirect(url_for("admin.feedback"))
