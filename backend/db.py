import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg
from flask import current_app

from .config import CITIES, CATEGORIES
from .postgres import Connection

INTEGRITY_ERRORS = (sqlite3.IntegrityError, psycopg.IntegrityError)
DATABASE_ERRORS = (sqlite3.DatabaseError, psycopg.Error)

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    category    TEXT NOT NULL,
    date        TEXT NOT NULL DEFAULT '',
    city        TEXT NOT NULL,
    location    TEXT NOT NULL DEFAULT '',
    map_link    TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    image       TEXT NOT NULL DEFAULT '',
    link        TEXT NOT NULL DEFAULT '#',
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS feedback (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id   INTEGER NOT NULL,
    rating     INTEGER NOT NULL,
    comment    TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_feedback_event_id ON feedback (event_id);

-- Small key/value table used to remember one-time actions (like seeding).
CREATE TABLE IF NOT EXISTS app_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

EVENTS_SEEDED_KEY = "events_seeded"

# The events that used to be hardcoded in app.py. IDs are kept EXACTLY as
# before so existing feedback (which stores event_id) still points to the
# right event. Text is copied unchanged.
SEED_EVENTS = [
    {
        "id": 1,
        "name": "سڤن أبها",
        "category": "فعاليات",
        "date": "Ongoing",
        "city": "Abha",
        "location": "أبها",
        "map_link": "https://maps.app.goo.gl/2eQRvjPPQR1TFjcx7?g_st=ic",
        "description": "وجهة ترفيهية تضم تجارب وأنشطة متنوعة للعائلات والشباب والزوار.",
        "image": "seven-abha.jpeg",
        "link": "#",
    },
    {
        "id": 2,
        "name": "رجال ألمع",
        "category": "ثقافية",
        "date": "",
        "city": "Rijal Alma",
        "location": "رجال ألمع التراثية، منطقة عسير",
        "map_link": "https://maps.app.goo.gl/enkiAoYGq7kh4q967?g_st=ic",
        "description": "قرية رجال ألمع التراثية، وجهة سياحية تجمع بين التاريخ والثقافة والطبيعة في قلب عسير, تتميز بقصورها الحجرية الشاهقة وعمارتها التقليديةو وتقدم للزوار تجربة للتعرف على التراث العسيري والفنون الشعبية.",
        "image": "rigal-alma.jpg",
        "link": "#",
    },
    {
        "id": 3,
        "name": "بلاد عسير | قرية الجو",
        "category": "أنشطة خارجية",
        "date": "",
        "city": "Abha",
        "location": "أبها",
        "map_link": "https://maps.app.goo.gl/y9kiFz8vmxDoUvuP8?g_st=ic",
        "description": "وجهة جنوبية بروح الأولين، تجمع بين جمال الطبيعة وبساطة العيش، من المبيت في بيوت القرية القديمة إلى تذوق أكل أهل الديرة والمغامرات بين الجبال، تعيش فيها عسير بكل تفاصيلها، بعيد عن صخب المدينة",
        "image": "bayt-abi-ali.jpeg",
        "link": "#",
    },
]


# ---------------------------------------------------------------------------


@contextmanager
def db_connection(write=False):
    if current_app.config.get("DATABASE_URL"):
        conn = Connection(current_app.config["DATABASE_URL"])
        if write:
            with conn.raw.transaction():
                yield conn
        else:
            yield conn
        return
    conn = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
    finally:
        conn.close()


def rows(sql, args=()):
    with db_connection() as c:
        return [dict(r) for r in c.execute(sql, args)]


def one(sql, args=()):
    result = rows(sql, args)
    return result[0] if result else None


def execute(sql, args=()):
    with db_connection(write=True) as c:
        cursor = c.execute(sql, args)
        if cursor.description:
            return cursor.fetchone()["id"]
        return getattr(cursor, "lastrowid", None)


def backup(path, source):
    folder = path.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"before-{uuid4().hex}.db"
    copy = sqlite3.connect(target)
    try:
        source.backup(copy)
        if (copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or list(copy.iterdump()) != list(source.iterdump())):
            raise RuntimeError("Backup verification failed")
    finally:
        copy.close()
    print("Verified backup:", target)


def upgrade_catalog(c):
    c.execute("ALTER TABLE cities ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")
    c.execute("ALTER TABLE categories ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")
    c.execute("CREATE UNIQUE INDEX unique_event ON events(name,city,date)")
    c.execute("PRAGMA user_version=2")


def init_db():
    if current_app.config.get("DATABASE_URL"):
        return
    path = Path(current_app.config["DATABASE"])
    with db_connection() as c:
        if c.execute("PRAGMA user_version").fetchone()[0] == 2:
            return
        c.execute("BEGIN IMMEDIATE")
        version = c.execute("PRAGMA user_version").fetchone()[0]
        if version == 2:
            return
        if version not in (0, 1):
            raise RuntimeError("Unsupported database version")
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if tables:
            # Separate read connection while holding a lock against writes.
            source = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
            try:
                backup(path, source)
            finally:
                source.close()
        if version == 1:
            upgrade_catalog(c)
            return
        if "feedback" in tables:
            known = {e["id"] for e in SEED_EVENTS}
            for r in c.execute("SELECT event_id,count(*) FROM feedback GROUP BY event_id"):
                print("Unverified historical feedback:", r[0], r[1], "known ID:", r[0] in known)
        for statement in SCHEMA.split(";"):
            if statement.strip():
                c.execute(statement)
        c.execute("ALTER TABLE feedback ADD COLUMN verified INTEGER NOT NULL DEFAULT 0")
        c.execute("ALTER TABLE feedback ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
        c.execute("ALTER TABLE events ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0")
        c.execute("ALTER TABLE events ADD COLUMN start TEXT DEFAULT ''")
        c.execute("CREATE TABLE admins(username TEXT PRIMARY KEY, password_hash TEXT NOT NULL)")
        c.execute("CREATE TABLE cities(id INTEGER PRIMARY KEY, code TEXT UNIQUE, name TEXT UNIQUE NOT NULL)")
        c.execute("CREATE TABLE categories(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL)")
        c.executemany("INSERT INTO cities(code,name) VALUES(?,?)", CITIES.items())
        c.executemany("INSERT INTO categories(name) VALUES(?)", [(n,) for n in CATEGORIES])
        if "events" not in tables and not c.execute(
                "SELECT 1 FROM app_meta WHERE key=?", (EVENTS_SEEDED_KEY,)).fetchone():
            c.executemany("""INSERT INTO events
                (id,name,category,date,city,location,map_link,description,image,link)
                VALUES(:id,:name,:category,:date,:city,:location,:map_link,:description,:image,:link)""",
                          SEED_EVENTS)
            c.execute("INSERT INTO app_meta VALUES(?, '1')", (EVENTS_SEEDED_KEY,))
        c.execute("""CREATE VIEW visible_feedback AS SELECT f.* FROM feedback f
                    JOIN events e ON e.id=f.event_id WHERE f.verified=1 AND f.hidden=0
                    AND f.rating BETWEEN 1 AND 5 AND e.deleted=0""")
        upgrade_catalog(c)


def cities():
    return {r["code"]: r["name"] for r in rows("SELECT * FROM cities WHERE deleted=0 ORDER BY id")}


def categories():
    return {r["name"]: "" for r in rows("SELECT * FROM categories WHERE deleted=0 ORDER BY id")}


def get_events(category=""):
    return rows("SELECT * FROM events WHERE deleted=0 AND (?='' OR category=?) ORDER BY id",
                (category, category))


def get_event(event_id):
    return one("SELECT * FROM events WHERE id=? AND deleted=0", (event_id,))


def get_rating_summary():
    return {r["event_id"]: (round(float(r["avg"]), 1), r["n"]) for r in rows(
        "SELECT event_id,AVG(rating) avg,COUNT(*) n FROM visible_feedback GROUP BY event_id")}


def get_event_feedback(event_id):
    return rows("SELECT * FROM visible_feedback WHERE event_id=? ORDER BY id DESC", (event_id,))


def add_feedback(event_id, rating, comment):
    execute("""INSERT INTO feedback(event_id,rating,comment,verified)
               SELECT id,?,?,1 FROM events WHERE id=? AND deleted=0""", (rating, comment, event_id))

