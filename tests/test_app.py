import io
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from backend import config, db


class AseerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        folder = Path(cls.temp.name)
        cls.path = folder / "copy.db"
        original = min((config.ROOT / "backups").glob("before-*.db"),
                       key=lambda p: p.stat().st_mtime, default=None)
        if original:
            shutil.copyfile(original, cls.path)
        else:
            # A clean checkout must not need a private database or backup.
            fixture = sqlite3.connect(cls.path)
            with fixture:
                fixture.execute("""CREATE TABLE feedback(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id INTEGER NOT NULL,rating INTEGER NOT NULL,comment TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
                fixture.executemany("INSERT INTO feedback(event_id,rating) VALUES(?,?)",
                                    [(1,1),(1,5),(2,5),(2,5)])
            fixture.close()
        with sqlite3.connect(cls.path) as c:
            cls.legacy = c.execute("SELECT * FROM feedback ORDER BY id").fetchall()
        c.close()
        with patch.object(config, "DB_PATH", cls.path), patch.object(config, "UPLOADS", folder / "images"), patch.dict(
                os.environ, {"ASEER_ENV":"local","VERCEL":"","COOKIE_SECURE":"0","FLASK_DEBUG":"0"}):
            from app import app
        cls.app = app
        assert app.config["DATABASE"] == cls.path and app.config["UPLOADS"] == folder / "images"
        cls.app.config.update(TESTING=True, SESSION_COOKIE_SECURE=False)

        cls.password = secrets.token_urlsafe(20)
        result = app.test_cli_runner().invoke(args=["create-admin"], env={
            "ADMIN_USERNAME": "tester", "ADMIN_PASSWORD": cls.password})
        assert result.exit_code == 0, result.output
        cls.base = folder / "base.db"
        shutil.copyfile(cls.path, cls.base)

    @classmethod
    def tearDownClass(cls):

        cls.temp.cleanup()

    def setUp(self):
        shutil.copyfile(self.base, self.path)
        context = self.app.app_context()
        context.push()
        self.addCleanup(context.pop)
        self.client = self.app.test_client()
        self.app.extensions["limiter"].copy().pop().reset()
        self.token()

    def token(self):
        from flask import g
        g.pop("csrf_token", None)
        page = self.client.get("/admin/login").text
        self.csrf = re.search('name="csrf_token" value="([^"]+)"', page)[1]

    def post(self, url, **fields):
        response = self.client.post(url, data=dict(csrf_token=self.csrf, **fields))
        self.addCleanup(response.request.input_stream.close)
        return response

    def login(self):
        self.assertEqual(self.post("/admin/login", username="tester", password=self.password).status_code, 302)
        self.token()

    def test_migration(self):
        for _ in range(3):
            db.init_db()
        self.assertEqual([e["id"] for e in db.get_events()], [1,2,3])
        self.assertEqual(len(self.legacy), 4)
        self.assertEqual([tuple(r.values()) for r in db.rows(
            "SELECT id,event_id,rating,comment,created_at FROM feedback ORDER BY id")], self.legacy)
        self.assertFalse(db.get_rating_summary())
        backup = next((self.path.parent / "backups").glob("*.db"))
        with sqlite3.connect(backup) as c:
            self.assertEqual(c.execute("SELECT * FROM feedback ORDER BY id").fetchall(), self.legacy)
        c.close()

    def test_public(self):
        self.assertEqual(self.client.get("/").text.count("card event "), 3)
        self.assertEqual(self.client.get("/", query_string={"category":"ثقافية"}).text.count("card event "), 1)
        self.assertEqual(self.client.get("/event/99").status_code, 404)
        self.assertIn("لا توجد تقييمات", self.client.get("/event/1").text)
        for asset in ["videos/aseer.mp4","style.css","js/main.js","fonts/thmanyah-serif-display-Bold.woff2"]:
            with self.client.get("/static/"+asset) as response:
                self.assertEqual(response.status_code, 200)

    def test_auth(self):
        self.assertNotEqual(db.one("SELECT * FROM admins")["password_hash"], self.password)
        self.assertEqual(self.client.get("/admin/").status_code, 302)
        self.assertEqual(self.client.post("/admin/login").status_code, 400)
        self.assertEqual(self.post("/admin/login", username="tester", password="wrong").status_code, 401)
        self.login()
        for page in ["","events","events/1","events/new","events/1/edit","cities","categories","feedback"]:
            self.assertEqual(self.client.get("/admin/"+page).status_code, 200)
        self.assertEqual(self.client.post("/admin/events/1/archive").status_code, 400)
        self.post("/admin/logout")
        self.assertEqual(self.client.get("/admin/events").status_code, 302)

    def test_limit(self):
        for _ in range(5):
            self.post("/admin/login", password="wrong")
        self.assertEqual(self.post("/admin/login").status_code, 429)

    def test_feedback(self):
        self.assertEqual(self.client.post("/event/1/feedback").status_code,400)
        self.assertEqual(self.post("/event/1/feedback", rating=6).status_code,400)
        self.post("/event/1/feedback", rating=3, comment="<script>alert()</script>")
        self.assertEqual(db.get_rating_summary(), {1:(3,1)})
        self.assertIn("&lt;script&gt;", self.client.get("/event/1").text)
        self.login()
        self.assertIn("<strong>3.0</strong>", self.client.get("/admin/").text)
        self.assertEqual(self.post(f"/admin/feedback/{self.legacy[0][0]}/show").status_code,404)
        id = db.get_event_feedback(1)[0]["id"]
        self.post(f"/admin/feedback/{id}/hide")
        self.assertEqual(db.get_rating_summary(), {})
        self.post(f"/admin/feedback/{id}/show")
        self.assertEqual(db.get_rating_summary(), {1:(3,1)})

    def test_catalog(self):
        self.login()
        for kind in ("cities","categories"):
            path = "/admin/"+kind
            self.post(path,name="اختبار")
            id = db.one(f"SELECT id FROM {kind} WHERE name=?", ("اختبار",))["id"]
            self.post(path,id=id,name="تعديل")
            self.assertTrue(db.one(f"SELECT id FROM {kind} WHERE name='تعديل'"))
            self.post(path,id=id,action="delete")
            self.assertTrue(db.one(f"SELECT deleted FROM {kind} WHERE id=?", (id,))["deleted"])
            self.post(path,id=id,action="restore")
            self.assertFalse(db.one(f"SELECT deleted FROM {kind} WHERE id=?", (id,))["deleted"])

    def test_crud(self):
        self.login()
        fields = dict(name="تجربة", location="أبها", city="Abha", category="ثقافية")
        path = "/admin/events/new"
        for content in [b"invalid", b"a"*5300000]:
            with self.post(path, **fields, image=(io.BytesIO(content),"a.jpg")) as response:
                self.assertEqual(response.status_code,400)
                response.request.close()
        image = io.BytesIO()
        Image.new("RGB",(10,10)).save(image,"PNG")
        image.seek(0)
        self.assertEqual(self.post(path, **fields, image=(image,"../../a.png")).status_code,302)
        item = db.get_event(4)
        self.assertRegex(item["image"],r"^uploads/[a-f0-9]{32}.jpg$")
        self.assertEqual(self.post(path, **fields).status_code,400)
        fields["name"]="تعديل"
        self.post("/admin/events/4/edit", **fields)
        self.assertEqual(db.get_event(4)["name"], "تعديل")
        self.post("/admin/events/1/archive")
        db.init_db()
        self.assertIsNone(db.get_event(1))
        self.assertEqual(self.client.get("/event/1").status_code,404)
        self.post("/admin/events/1/restore")
        self.assertTrue(db.get_event(1))


    def test_rollback(self):
        source = next((self.path.parent / "backups").glob("*.db"))
        shutil.copyfile(source, self.path)
        with patch.object(db, "upgrade_catalog", side_effect=RuntimeError("test rollback")):
            with self.assertRaises(RuntimeError):
                db.init_db()
        self.assertFalse(db.one("SELECT 1 FROM sqlite_master WHERE name='events'"))
        self.assertEqual(len(db.rows("SELECT * FROM feedback")), 4)

    def test_backup_failure(self):
        source = next((self.path.parent / "backups").glob("*.db"))
        shutil.copyfile(source, self.path)
        with patch.object(db, "backup", side_effect=OSError("no space")):
            with self.assertRaises(OSError):
                db.init_db()
        self.assertEqual(self.path.read_bytes(), source.read_bytes())

    def test_archive_and_filters(self):
        self.login()
        self.post("/event/1/feedback", rating=5)
        self.post("/event/2/feedback", rating=1)
        page = self.client.get("/admin/feedback?event=1&rating=5").text
        self.assertEqual(page.count("<article>"), 1)
        self.assertNotIn("سجل تاريخي", page)
        self.post("/admin/events/1/archive")
        self.assertEqual(db.get_rating_summary(), {2:(1,1)})
        self.post("/admin/cities", id=1, action="delete")
        self.assertIn("Abha", db.cities())
        self.post("/admin/events/1/restore")
        self.assertEqual(len(db.get_rating_summary()), 2)

    def test_real_jpeg_upload_and_rollback(self):
        self.login()
        poster = config.ROOT / "static/images/seven-abha.jpeg"
        folder = self.app.config["UPLOADS"]
        before = set(folder.glob("*"))
        fields = dict(name="اختبار الصورة", location="أبها", city="Abha", category="ثقافية")

        def upload():
            with poster.open("rb") as stream:
                return self.post("/admin/events/new", **fields, image=(stream, poster.name))

        response = upload()
        self.assertEqual(response.status_code, 302)
        event = db.one("SELECT * FROM events WHERE name=?", (fields["name"],))
        self.assertIn(event["image"], self.client.get(response.location).text)
        self.assertIn(event["image"], self.client.get(f"/event/{event['id']}").text)
        saved = folder / Path(event["image"]).name
        with Image.open(saved) as image:
            self.assertEqual(image.format, "JPEG")
            image.load()
        self.assertEqual(upload().status_code, 400)
        fields["name"] = "اختبار فشل الإدخال"
        db.execute("""CREATE TRIGGER reject_event BEFORE INSERT ON events
                      BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        self.assertEqual(upload().status_code, 400)
        self.assertEqual(len(db.get_events()), 4)
        self.assertEqual(set(folder.glob("*")) - before, {saved})
