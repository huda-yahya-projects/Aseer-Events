import json
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

from backend import media
from backend.config import ROOT
from backend.init import create_app
from backend.postgres import migration_url, runtime_url, validate_url
from prepare_static import build


class ProductionTests(unittest.TestCase):
    pooled = "postgresql://test-pooler.example.invalid/db?sslmode=require"
    direct = "postgresql://test.example.invalid/db?sslmode=require"

    def test_runtime_aliases(self):
        with patch.dict(os.environ, {"STORAGE_DATABASE_URL":self.pooled,
                "DATABASE_URL":self.direct, "STORAGE_DATABASE_URL_UNPOOLED":self.direct,
                "VERCEL":"1", "SECRET_KEY":secrets.token_hex(32)}, clear=True), patch.object(
                media, "credentials"), patch("psycopg.connect") as connect:
            self.assertEqual(create_app().config["DATABASE_URL"], self.pooled)
            os.environ["STORAGE_DATABASE_URL"] = " "
            os.environ["DATABASE_URL"] = self.pooled
            self.assertEqual(runtime_url(), self.pooled)
            del os.environ["DATABASE_URL"]
            self.assertEqual(runtime_url(), self.direct)
            connect.assert_not_called()

    def test_direct_migration_only(self):
        with patch.dict(os.environ, {"STORAGE_DATABASE_URL":self.pooled,
                "DATABASE_URL":self.pooled}, clear=True):
            with self.assertRaises(RuntimeError):
                migration_url()
            os.environ["MIGRATION_DATABASE_URL"] = self.direct
            self.assertEqual(migration_url(), self.direct)
            os.environ["MIGRATION_DATABASE_URL"] = self.pooled
            os.environ["STORAGE_DATABASE_URL_UNPOOLED"] = self.direct
            self.assertEqual(migration_url(), self.direct)
            os.environ["STORAGE_DATABASE_URL_UNPOOLED"] = self.pooled
            with self.assertRaises(RuntimeError):
                migration_url()

    def test_local_sqlite_ignores_neon(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
                "STORAGE_DATABASE_URL":self.pooled, "DATABASE_URL":self.pooled,
                "STORAGE_DATABASE_URL_UNPOOLED":self.direct}, clear=True), patch(
                "backend.init.load_dotenv"), patch("psycopg.connect") as connect:
            path = Path(folder) / "local.db"
            app = create_app({"DATABASE":path})
            self.assertIsNone(app.config["DATABASE_URL"])
            self.assertTrue(path.exists())
            connect.assert_not_called()

    def test_static_files(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder)
            build(output)
            self.assertFalse((output / "images/uploads").exists())
            for path in (ROOT / "static").rglob("*"):
                if path.is_file() and "uploads" not in path.parts:
                    self.assertEqual(path.read_bytes(), (output / path.relative_to(ROOT / "static")).read_bytes())

    def test_no_sqlite_fallback(self):
        with patch.dict(os.environ, {"VERCEL":"1","SECRET_KEY":secrets.token_hex(32)}, clear=True):
            with self.assertRaises(RuntimeError):
                create_app()
        with self.assertRaises(RuntimeError):
            validate_url("postgresql://example.invalid/db?sslmode=disable")
        self.assertTrue(validate_url("postgresql://example.invalid/db?sslmode=require&channel_binding=require"))

    def test_cloudinary_sdk_offline(self):
        from cloudinary import uploader
        image = (ROOT / "static/images/seven-abha.jpeg").read_bytes()
        key = "aseer-events/events/"+secrets.token_hex(12)
        url = "https://res.cloudinary.com/mock/image/upload/"+key+".jpg"
        reply = Mock(status=200,headers={},data=json.dumps({"public_id":key,"secure_url":url}).encode())
        with patch.dict(os.environ, {"CLOUDINARY_CLOUD_NAME":"mock",
                "CLOUDINARY_API_KEY":secrets.token_hex(8),"CLOUDINARY_API_SECRET":secrets.token_hex(24)}), patch.object(
                    uploader._http, "request", return_value=reply) as send:
            self.assertEqual(media.upload(image, key), url)
            args = send.call_args.kwargs
            self.assertEqual(args["url"], "https://api.cloudinary.com/v1_1/mock/image/upload")
            fields = dict(args["fields"])
            self.assertEqual(fields["file"][1], image)
            self.assertIn("signature",fields)
            self.assertNotIn("api_secret",fields)
            self.assertEqual(fields["overwrite"],"0")
