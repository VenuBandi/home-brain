"""Portable installer checks: backups, custom routes, corruption and rollback."""
import ast
import contextlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import apply_live_world as installer
from package_live_world import build


class InstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory()
        with contextlib.redirect_stdout(io.StringIO()):
            cls.archive = build(Path(cls.shared.name))
        cls.original_server = (ROOT / "tests/fixtures/original_world_server.py.txt").read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.shared.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        (self.project / "static").mkdir(parents=True)
        (self.project / "static/world.html").write_text("original local world")
        (self.project / "world_server.py").write_bytes(self.original_server)
        (self.project / ".env").write_text("DEMO_SETTING=preserve-this\n")
        with zipfile.ZipFile(self.archive) as archive:
            archive.extractall(self.root / "download")
        self.package = self.root / "download/Home_Brain_Realistic_Update"

    def apply(self, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return installer.apply(self.project, self.package, **kwargs)

    def test_installs_valid_assets_and_backs_up_originals(self):
        backup = self.apply()
        self.assertIn("A home, understood.", (self.project / "static/world.html").read_text())
        self.assertTrue((self.project / "static/vendor/three.module.js").is_file())
        self.assertEqual((backup / "files/static/world.html").read_text(), "original local world")
        self.assertEqual((self.project / ".env").read_text(), "DEMO_SETTING=preserve-this\n")
        self.assertIn(".home-brain-backups/", (self.project / ".gitignore").read_text())

    def test_restore_recovers_existing_files_and_removes_added_assets(self):
        backup = self.apply()
        installer.restore(backup)
        self.assertEqual((self.project / "world_server.py").read_bytes(), self.original_server)
        self.assertEqual((self.project / "static/world.html").read_text(), "original local world")
        self.assertFalse((self.project / "static/world.js").exists())
        self.assertEqual((self.project / ".env").read_text(), "DEMO_SETTING=preserve-this\n")

    def test_custom_backend_routes_are_preserved_and_assets_actually_serve(self):
        custom = self.original_server.decode() + '\n@app.get("/my-custom-route")\nasync def custom():\n    return {"kept": True}\n'
        (self.project / "world_server.py").write_text(custom)
        self.apply()
        updated = (self.project / "world_server.py").read_text()
        self.assertIn('"/my-custom-route"', updated)
        ast.parse(updated)
        namespace = runpy.run_path(str(self.project / "world_server.py"), run_name="patched_world_test")
        from fastapi.testclient import TestClient
        with TestClient(namespace["app"]) as client:
            self.assertEqual(client.get("/my-custom-route").json(), {"kept": True})
            self.assertIn("A home, understood.", client.get("/").text)
            self.assertEqual(client.get("/static/world.js").status_code, 200)

    def test_corrupt_payload_is_rejected_before_any_write(self):
        (self.package / "payload/static/world.css").write_text("incomplete download")
        with self.assertRaisesRegex(ValueError, "integrity check"):
            self.apply()
        self.assertEqual((self.project / "world_server.py").read_bytes(), self.original_server)
        self.assertFalse((self.project / ".home-brain-backups").exists())

    def test_dry_run_does_not_write_or_make_backups(self):
        self.assertIsNone(self.apply(dry_run=True))
        self.assertEqual((self.project / "static/world.html").read_text(), "original local world")
        self.assertFalse((self.project / ".home-brain-backups").exists())

    def test_symlink_escape_is_rejected(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.project / "static/vendor").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(list(outside.iterdir()), [])
        self.assertEqual((self.project / "world_server.py").read_bytes(), self.original_server)

    def test_mid_update_failure_rolls_back_existing_files(self):
        real_write = installer.atomic_write
        calls = 0
        def fail_once(path, data):
            nonlocal calls
            calls += 1
            if calls == 3:
                raise OSError("test interrupted write")
            return real_write(path, data)
        with patch.object(installer, "atomic_write", side_effect=fail_once):
            with self.assertRaises(OSError):
                self.apply()
        self.assertEqual((self.project / "world_server.py").read_bytes(), self.original_server)
        self.assertEqual((self.project / "static/world.html").read_text(), "original local world")

    def test_future_imports_and_custom_routes_remain_valid(self):
        source = '"""Custom app."""\nfrom __future__ import annotations\nfrom pathlib import Path\nfrom fastapi import FastAPI\napp = FastAPI()\nHTML_PATH = Path("/old/world.html")\n'
        ast.parse(installer.patch_local_server(source))

    def test_builder_works_when_original_commit_is_unavailable(self):
        real_output = subprocess.check_output

        def without_original(command, **kwargs):
            if command[:3] == ["git", "rev-parse", "--verify"]:
                raise subprocess.CalledProcessError(128, command)
            return real_output(command, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch("package_live_world.subprocess.check_output", side_effect=without_original), contextlib.redirect_stdout(io.StringIO()):
            archive_path = build(Path(directory))
            with zipfile.ZipFile(archive_path) as archive:
                manifest = json.loads(archive.read("Home_Brain_Realistic_Update/manifest.json"))
                self.assertEqual(manifest["source_patch_base"], "4b825dc642cb6eb9a060e54bf8d69288fbee4904")
                self.assertTrue(archive.read("Home_Brain_Realistic_Update/source-changes.patch"))


if __name__ == "__main__":
    unittest.main()
