"""PostgreSQL runtime adapter. Schema changes belong to the offline importer."""
import os
import re
from urllib.parse import urlsplit

import psycopg
from flask import g
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row


def runtime_url():
    for name in ("STORAGE_DATABASE_URL", "DATABASE_URL", "STORAGE_DATABASE_URL_UNPOOLED"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return None


def migration_url():
    url = (os.getenv("STORAGE_DATABASE_URL_UNPOOLED", "").strip()
           or os.getenv("MIGRATION_DATABASE_URL", "").strip())
    if not url:
        raise RuntimeError("Set STORAGE_DATABASE_URL_UNPOOLED or MIGRATION_DATABASE_URL")
    validate_url(url)
    host = conninfo_to_dict(url)["host"].lower()
    if "," in host or "-pooler" in host.split(".")[0]:
        raise RuntimeError("Migration requires one direct, unpooled PostgreSQL endpoint")
    return url


def validate_url(url):
    try:
        if urlsplit(url).scheme not in ("postgres", "postgresql"):
            raise ValueError
        options = conninfo_to_dict(url)
        if not options.get("host") or not options.get("dbname"):
            raise ValueError
        if options.get("sslmode") not in ("require", "verify-ca", "verify-full"):
            raise ValueError
    except (ValueError, psycopg.Error):
        raise RuntimeError("Invalid PostgreSQL URL or missing TLS sslmode") from None
    return url


def close_connection(error=None):
    conn = g.pop("pg_connection", None)
    if conn is not None:
        conn.close()


class Connection:
    def __init__(self, url):
        if "pg_connection" not in g:
            g.pg_connection = psycopg.connect(url, row_factory=dict_row, autocommit=True,
                                              prepare_threshold=None, connect_timeout=10)
        self.raw = g.pg_connection

    def execute(self, sql, args=()):
        # Only application-owned SQL templates use these two placeholder styles.
        if isinstance(args, dict):
            sql = re.sub(r"(?<!:):([a-z_]+)", r"%(\1)s", sql)
        else:
            sql = sql.replace("?", "%s")
        return self.raw.execute(sql, args)
