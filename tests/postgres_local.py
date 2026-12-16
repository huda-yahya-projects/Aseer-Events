"""Integration checks for a disposable local PostgreSQL cluster only."""
import os
import secrets
import sys
import re
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from migrate_neon import snapshot, transfer, ROOT


def check(conn, url):
    source = snapshot()
    images = []

    def upload(content, public_id):
        assert content
        images.append(public_id)
        return "https://res.cloudinary.com/mock/image/upload/" + public_id + ".jpg"

    def fail_upload(content, public_id):
        raise OSError("simulated failure")

    if source[1]:
        try:
            transfer(conn, source, fail_upload)
        except OSError:
            assert conn.execute("SELECT to_regclass('public.events')").fetchone()[0] is None
        else:
            raise AssertionError("Expected rollback")
    print(transfer(conn, source, upload))
    assert transfer(conn, source, upload).startswith("Already")
    settings_sql = (ROOT/"backend/site_settings.sql").read_text(encoding="utf-8")
    conn.execute(settings_sql)
    conn.execute(settings_sql)
    assert len(images) == len(source[1])
    assert not conn.execute("SELECT 1 FROM visible_feedback WHERE verified=0").fetchone()
    assert conn.execute("SELECT COUNT(*) FROM admins").fetchone()[0] == len(source[0]["admins"])
    print("Rollback, repeat import, row comparison, historical isolation: OK")

    from backend import db, media
    with patch.dict(os.environ, {"VERCEL":"1","SECRET_KEY":secrets.token_hex(32),
                                  "DATABASE_URL":url}, clear=True), patch.object(
            media, "credentials", return_value={}), patch("backend.postgres.validate_url"):
        from app import app
    app.config.update(TESTING=True)
    client = app.test_client()
    base = "https://localhost"
    def get(path):
        r = client.get(path, base_url=base)
        assert r.status_code == 200, (path, r.status_code)
        return r.text

    def token():
        return re.search('name="csrf_token" value="([^"]+)"', get("/admin/login"))[1]

    def post(path, status=302, **data):
        response = client.post(path, data=dict(data,csrf_token=csrf),base_url=base,
                               headers={"Referer":base + "/"})
        assert response.status_code == status, (path,response.status_code)
        return response

    password = secrets.token_urlsafe(20)
    result = app.test_cli_runner().invoke(args=["create-admin"], env={
        "ADMIN_USERNAME":"temporary-test", "ADMIN_PASSWORD":password})
    assert result.exit_code == 0, result.exception
    csrf = token()
    post("/admin/login",username="temporary-test",password=password)
    csrf = token()
    for path in ("/","/admin/","/admin/events","/admin/events/new","/admin/feedback",
                 "/admin/categories","/admin/cities"):
        get(path)
    get("/admin/settings")
    settings = dict(kind="video",title="Local PG test",intro="Intro",button="Explore",revision=0)
    post("/admin/settings",**settings)
    assert settings["title"] in get("/")
    assert conn.execute("SELECT revision FROM site_settings").fetchone()[0]==1
    post("/admin/settings",status=400,**settings)
    post("/admin/settings",**dict(settings,revision=1,title="Second save"))
    assert "Second save" in get("/")
    for table in ("cities","categories"):
        path = "/admin/"+table
        post(path, name="test")
        rid = conn.execute(sql.SQL("SELECT id FROM {} WHERE name='test'").format(
            sql.Identifier(table))).fetchone()[0]
        post(path, name="edited", id=rid)
        post(path, action="delete", id=rid)
        post(path, action="restore", id=rid)
        assert "edited" in get(path)
    city = conn.execute("SELECT code FROM cities WHERE name='edited'").fetchone()[0]
    fields = dict(city=city, category="edited", location="Abha", name="new")
    poster = ROOT / "static/images/seven-abha.jpeg"
    with patch.object(media, "upload", side_effect=upload), patch.object(media, "discard") as discard:
        with poster.open("rb") as stream:
            new = post("/admin/events/new",image=(stream,poster.name), **fields)
        path = new.location
        eid = int(path.split("/")[-1])
        assert eid > max(e["id"] for e in source[0]["events"])
        assert images[-1] in get(path)
        assert images[-1] in get("/event/"+str(eid))
        post("/admin/events/new",400,**fields)
        with patch.object(db, "execute",side_effect=psycopg.IntegrityError()):
            with poster.open("rb") as stream:
                post(path+"/edit",400,image=(stream,poster.name),**fields)
            discard.assert_called_once()
        fields["name"]="changed"
        post(path+"/edit",**fields)
        assert "changed" in get("/admin/events?q=changed")
        post("/event/"+str(eid)+"/feedback",rating="5",comment="postgres-test")
        fid = conn.execute("SELECT id FROM feedback WHERE comment='postgres-test'").fetchone()[0]
        assert "postgres-test" in get("/admin/feedback?rating=5&event="+str(eid))
        post(f"/admin/feedback/{fid}/hide")
        assert "postgres-test" not in get("/event/"+str(eid))
        post(f"/admin/feedback/{fid}/show")
        assert "postgres-test" in get("/event/"+str(eid))
        post(path+"/archive")
        assert client.get("/event/"+str(eid),base_url=base).status_code==404
        post(path+"/restore")
        assert "changed" in get("/event/"+str(eid))
        get("/admin/")
    post("/admin/logout")
    csrf = token()
    for _ in range(4):
        post("/admin/login",401,username="temporary-test",password="wrong")
    post("/admin/login",429)
    print("PostgreSQL admin login, CRUD, media mocks, feedback, archive, rate limits: OK")


if __name__ == "__main__":
    # Never read DATABASE_URL. Only a temporary database on loopback is allowed.
    from psycopg.conninfo import make_conninfo
    name = "aseer_test_"+uuid4().hex
    dsn = make_conninfo(host="127.0.0.1",hostaddr="127.0.0.1",port=55782,
                        user="tester",password=os.environ["PGPASSWORD"],dbname="postgres")
    with psycopg.connect(dsn, autocommit=True) as server:
        server.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            local = make_conninfo(dsn, dbname=name)
            with psycopg.connect(local, autocommit=True) as connection:
                check(connection, local)
        finally:
            server.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
