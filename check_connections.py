"""Read-only service probes. No Flask startup, migration or credential output."""
import argparse
import getpass
import os
import warnings
import sys
import logging
from urllib.parse import urlsplit
from psycopg.conninfo import conninfo_to_dict

import psycopg
from cloudinary import api
from backend.media import credentials
from backend.postgres import validate_url, migration_url


def probe(url):
    with psycopg.connect(url, connect_timeout=12, autocommit=True,
                         prepare_threshold=None) as conn:
        if not conn.pgconn.ssl_in_use:
            raise RuntimeError()
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout='8s'")
            return conn.execute("""SELECT current_database(),
                EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema='public')""").fetchone()


def prompt_values():
    if not sys.stdin.isatty():
        raise SystemExit("Use an interactive terminal. No values read.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        for name in ("STORAGE_DATABASE_URL", "STORAGE_DATABASE_URL_UNPOOLED",
                     "CLOUDINARY_CLOUD_NAME", "CLOUDINARY_API_KEY", "CLOUDINARY_API_SECRET"):
            value = getpass.getpass(name + " (hidden): ").strip()
            if not value:
                raise SystemExit("Missing value. Cancelled.")
            os.environ[name] = value


def main():
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", action="store_true", help="Read credentials without echoing or saving")
    if parser.parse_args().prompt:
        try:
            prompt_values()
        except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
            raise SystemExit("Cancelled. Use an interactive terminal with hidden input.") from None
    result = {}
    for name, pooled in [("STORAGE_DATABASE_URL", True), ("STORAGE_DATABASE_URL_UNPOOLED", False)]:
        if not os.getenv(name):
            print(name, "UNAVAILABLE")
            continue
        try:
            url = validate_url(os.environ[name]) if pooled else migration_url()
            host = urlsplit(url).hostname
            endpoint, _, domain = host.partition(".")
            params = conninfo_to_dict(url)
            if (not host.endswith(".neon.tech") or endpoint.endswith("-pooler") != pooled
                    or params.get("host") != host or "hostaddr" in params or "service" in params):
                print(name, "CHECK ENDPOINT TYPE")
                continue
            database, occupied = probe(url)
            result[name] = (endpoint.removesuffix("-pooler"), domain, database)
            print(name, "OK (TLS, read only)")
            if not pooled:
                print("Public schema:", "contains tables/views" if occupied else "no visible tables/views")
        except Exception:
            print(name, "FAILED")
    match = len(result) == 2 and len(set(result.values())) == 1
    print("Neon endpoint and database match:", "YES" if match else "NOT VERIFIED")
    try:
        options = credentials()
    except RuntimeError:
        print("Cloudinary UNAVAILABLE")
        return 1
    try:
        if api.ping(timeout=12, **options).get("status") != "ok":
            raise RuntimeError()
        print("Cloudinary authenticated ping OK")
    except Exception:
        print("Cloudinary ping FAILED")
        return 1
    return 0 if match else 1


if __name__ == "__main__":
    sys.exit(main())
