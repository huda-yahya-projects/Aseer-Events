"""Read-only local audit unless explicitly invoked with --apply and confirmation."""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg import sql
from dotenv import load_dotenv
from PIL import Image

from backend import media
from backend.config import ROOT, DB_PATH
from backend.postgres import migration_url

TABLES = {
    "admins": "username password_hash",
    "cities": "id code name deleted",
    "categories": "id name deleted",
    "events": "id name category date city location map_link description image link created_at updated_at deleted start",
    "feedback": "id event_id rating comment created_at verified hidden",
    "app_meta": "key value",
}


def snapshot(path=DB_PATH):
    data, uploads = {}, {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as c:
        c.execute("BEGIN")
        c.row_factory = sqlite3.Row
        if c.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or c.execute("PRAGMA user_version").fetchone()[0] != 2:
            raise ValueError("Unexpected SQLite schema or failed integrity check")
        for table, columns in TABLES.items():
            if {r[1] for r in c.execute(f"PRAGMA table_info({table})")} != set(columns.split()):
                raise ValueError("Unexpected columns in " + table)
            data[table] = [dict(row) for row in c.execute(f"SELECT * FROM {table} ORDER BY 1")]
    ids = {e["id"] for e in data["events"]}
    cities = {r["code"] for r in data["cities"]}
    categories = {r["name"] for r in data["categories"]}
    for row in data["feedback"]:
        if row["verified"] and (row["event_id"] not in ids or not 1 <= row["rating"] <= 5):
            raise ValueError("Invalid verified feedback")
    for row in data["events"]:
        if row["city"] not in cities or row["category"] not in categories:
            raise ValueError("Invalid event reference")
        image = row["image"]
        if media.is_cloud(image):
            continue
        base = (ROOT / "static/images").resolve()
        file = (base / image).resolve()
        if not file.is_relative_to(base) or not file.is_file():
            raise ValueError("Missing or unsafe image for event " + str(row["id"]))
        with Image.open(file) as picture:
            picture.load()
        if image.startswith("uploads/"):
            uploads[image] = file.read_bytes()
    hashes = {key: hashlib.sha256(content).hexdigest() for key,content in uploads.items()}
    digest = hashlib.sha256(json.dumps([data, hashes], sort_keys=True).encode()).hexdigest()
    return data, uploads, digest


def transfer(conn, snapshot_data, upload=media.upload):
    data, uploads, digest = snapshot_data
    with conn.transaction():
        conn.execute("SET LOCAL search_path TO public")
        conn.execute("SELECT pg_advisory_xact_lock(2026121401)")
        if conn.execute("SELECT to_regclass('public.aseer_import')").fetchone()[0]:
            if conn.execute("SELECT 1 FROM aseer_import WHERE source_digest=%s", (digest,)).fetchone():
                return "Already imported; no changes"
            raise ValueError("Different snapshot already imported")
        if conn.execute("SELECT 1 FROM information_schema.tables WHERE table_schema='public' LIMIT 1").fetchone():
            raise ValueError("Destination public schema must be empty")
        conn.execute((ROOT / "backend/schema.sql").read_text(encoding="utf-8"))
        # Retry-safe public IDs. An interrupted run never overwrites existing assets.
        urls = {name: upload(content, "aseer-events/import/" + hashlib.sha256(content).hexdigest())
                for name, content in uploads.items()}
        for table, names in TABLES.items():
            fields = names.split()
            ident = sql.Identifier(table)
            cols = sql.SQL(",").join(map(sql.Identifier, fields))
            placeholders = sql.SQL(",").join(sql.Placeholder() for _ in fields)
            insert = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(ident, cols, placeholders)
            expected = {}
            for source in data[table]:
                row = source.copy()
                if table == "events":
                    row["image"] = urls.get(row["image"], row["image"])
                for key in ("created_at", "updated_at"):
                    if row.get(key):
                        row[key] = datetime.fromisoformat(row[key])
                values = tuple(row[k] for k in fields)
                conn.execute(insert, values)
                expected[values[0]] = values
            actual = conn.execute(sql.SQL("SELECT {} FROM {}").format(cols, ident)).fetchall()
            if len(actual) != len(expected) or any(expected.get(r[0]) != r for r in actual):
                raise ValueError("Verification failed for " + table)
            if fields[0] == "id" and expected:
                conn.execute("SELECT setval(pg_get_serial_sequence(%s,'id'),%s,true)",
                             (table, max(expected)))
        conn.execute("INSERT INTO aseer_import(source_digest) VALUES(%s)", (digest,))
    return "Import verified and committed"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    source = snapshot()
    for table, records in source[0].items():
        print(table, len(records))
    print("Historical feedback:", sum(not row["verified"] for row in source[0]["feedback"]))
    print("Local uploads:", len(source[1]))
    if not args.apply:
        print("Dry run only. No external connections.")
        return
    load_dotenv(ROOT / ".env")
    try:
        url = migration_url()
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
    if source[1]:
        media.credentials()
    from urllib.parse import urlsplit
    print("Destination host:", urlsplit(url).hostname, "database:", urlsplit(url).path)
    if input("Type IMPORT to create tables, copy records and upload images: ") != "IMPORT":
        raise SystemExit("Cancelled")
    with psycopg.connect(url, autocommit=True, connect_timeout=10) as conn:
        print(transfer(conn, source))


if __name__ == "__main__":
    try:
        main()
    except (psycopg.Error, OSError, ValueError, RuntimeError) as error:
        raise SystemExit("Stopped: " + type(error).__name__ + ". Check configuration, target schema and data.") from None
