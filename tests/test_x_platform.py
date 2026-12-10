import importlib.util
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "addon/x_platform"
SOURCE = ROOT / "integrations/x_entities/custom_components/extaas_com"
spec = importlib.util.spec_from_file_location("adapter", APP / "adapter.py")
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


class AdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ha = Path(tmp.name)
        self.dest = self.ha / "custom_components/extaas_com"

    def test_vendor_snapshot_matches_canonical_native_integration(self):
        def contents(root):
            return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                    if p.is_file() and "__pycache__" not in p.parts}
        self.assertEqual(contents(APP / "vendor/extaas_com"), contents(SOURCE))

    def test_clean_install_and_restart_keep_existing_files(self):
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "installed")
        manifest = self.dest / "manifest.json"
        self.assertEqual(json.loads(manifest.read_text())["domain"], "extaas_com")
        old_source = self.dest / "__init__.py"
        old_source.write_text("# existing custom configuration")
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "present")
        self.assertEqual(old_source.read_text(), "# existing custom configuration")

    def test_disabled_and_conflicting_destination_are_safe(self):
        self.assertEqual(adapter.install_component(SOURCE, self.ha, False), "disabled")
        self.assertFalse(self.dest.exists())
        self.dest.mkdir(parents=True)
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "conflict")
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_symlink_is_not_followed(self):
        elsewhere = self.ha / "elsewhere"
        elsewhere.mkdir()
        self.dest.parent.mkdir()
        self.dest.symlink_to(elsewhere, target_is_directory=True)
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "conflict")
        self.assertEqual(list(elsewhere.iterdir()), [])

    def test_newer_version_is_staged_then_backed_up_before_apply(self):
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "installed")
        manifest = self.dest / "manifest.json"
        previous = json.loads(manifest.read_text())
        previous["version"] = "2.9.9"
        manifest.write_text(json.dumps(previous))
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "staged")
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "staged")
        self.assertEqual(adapter.component_version(self.dest), (2, 9, 9))
        pending = self.dest / "new_version"
        self.assertEqual(adapter.component_version(pending), adapter.component_version(SOURCE))
        backups = self.ha / "backup"
        self.assertEqual(adapter.install_component(SOURCE, self.ha, apply_updates=True, backup_dir=backups), "updated")
        self.assertEqual(adapter.component_version(self.dest), adapter.component_version(SOURCE))
        self.assertFalse(pending.exists())
        self.assertEqual([adapter.component_version(path) for path in backups.iterdir()], [(2, 9, 9)])

    def test_does_not_downgrade(self):
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "installed")
        manifest = self.dest / "manifest.json"
        current = json.loads(manifest.read_text())
        current["version"] = "99.0.0"
        manifest.write_text(json.dumps(current))
        self.assertEqual(adapter.install_component(SOURCE, self.ha, apply_updates=True), "present")
        self.assertEqual(adapter.component_version(self.dest), (99, 0, 0))

    def test_workspace_uses_the_official_app_store_link(self):
        url = urlsplit(adapter.WORKSPACE_URL)
        self.assertEqual(url.hostname, "my.home-assistant.io")
        self.assertEqual(url.path, "/redirect/supervisor_app/")
        self.assertEqual(parse_qs(url.query), {
            "app": [f"{adapter.REPOSITORY_ID}_workspace_core"],
            "repository_url": [adapter.REPOSITORY],
        })

    def test_launcher_shows_real_versions_and_uses_shared_styles(self):
        self.assertEqual(adapter.version_labels(SOURCE, self.ha)[0], "—")
        self.assertEqual(adapter.install_component(SOURCE, self.ha), "installed")
        installed, available = adapter.version_labels(SOURCE, self.ha)
        self.assertEqual(installed, available)
        page = adapter.html_page("staged", installed, available).decode()
        self.assertIn("Update ready", page)
        self.assertIn(installed, page)
        self.assertIn('data-source="corporate_visual_identity.css"', page)
        self.assertIn('data-source="accessibility.css"', page)
        self.assertIn('class="_button"', page)
        self.assertNotIn('class="oux-button', page)
        self.assertNotIn("__X_PLATFORM_", page)
        self.assertIn("does not establish a data connection", page)

    def test_launcher_is_ingress_only(self):
        server = adapter.ThreadingHTTPServer(("127.0.0.1", 0), adapter.handler_for("installed"))
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        with self.assertRaises(HTTPError) as response:
            urlopen(url, timeout=3)
        self.assertEqual(response.exception.code, 403)
        with patch.object(adapter, "INGRESS_GATEWAY", "127.0.0.1"):
            with urlopen(url, timeout=3) as response:
                self.assertEqual(response.status, 200)
                page = response.read().decode()
            self.assertIn("X Entities files installed", page)
            self.assertIn("Open Workspace Core in Home Assistant", page)
