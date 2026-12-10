import base64
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from test_x_platform_runtime import runtime
from x_entities_updates import COMPONENT, DAY, check_if_due, fetch_update
from adapter import handler_for, install_component, component_version

SHA = "a" * 40


def git_blob(data):
    h = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
    return dict(type="file", encoding="base64", content=base64.b64encode(data).decode(), size=len(data), sha=h)


def fixture(version, entries=None):
    blobs = {"manifest.json": git_blob(json.dumps({"domain": "extaas_com", "version": version}).encode()),
             "__init__.py": git_blob(b"# Synthetic release\n")}
    def load(path):
        if path == "/git/ref/heads/main":
            return {"object": {"sha": SHA}}
        name, _, query = path.partition("?")
        assert query == "ref=" + SHA
        if name == "/contents/" + COMPONENT:
            return entries if entries is not None else [dict(type="file", name=k, sha=v["sha"]) for k,v in blobs.items()]
        return blobs[name.removeprefix("/contents/" + COMPONENT + "/")]
    return load


class XEntitiesUpdatesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "ha"
        self.config.mkdir()
        self.stamp = self.root / "last-check"
        self.options = self.root / "options.json"
        self.lock = self.root / "lock"
        self.source = fetch_update((0,0,0), self.root, fixture("3.1.0"))
        self.installed = self.config / "custom_components" / "extaas_com"

    def test_initial_install_then_stage_once_a_day_without_applying(self):
        self.assertEqual(install_component(self.source, self.config), "installed")
        calls = []
        def check(path):
            calls.append(path)
            return fixture("3.2.0")(path)
        self.assertEqual(check_if_due(1000, self.stamp, self.config, self.options, self.lock, check), "staged")
        self.assertEqual(component_version(self.installed), (3,1,0))
        staged = self.installed / "new_version"
        self.assertEqual(component_version(staged), (3,2,0))
        self.assertTrue((staged / ".x-platform-stage").is_file())
        self.assertEqual(sum(call.endswith("heads/main") for call in calls), 1)
        self.assertIsNone(check_if_due(1000 + DAY - 1, self.stamp, self.config, self.options, self.lock, check))
        self.assertEqual(sum(call.endswith("heads/main") for call in calls), 1)
        self.assertIsNone(check_if_due(1000 + DAY, self.stamp, self.config, self.options, self.lock, check))
        self.assertEqual(sum(call.endswith("heads/main") for call in calls), 2)
        with self.assertRaises(ValueError):
            install_component(staged, self.config, lock_path=self.lock, allow_initial_install=False,
                              apply_updates=True, expected_version="3.1.9", backup_dir=self.root / "backup")
        self.assertEqual(component_version(self.installed), (3,1,0))
        self.assertEqual(install_component(staged, self.config, lock_path=self.lock, allow_initial_install=False,
                         apply_updates=True, expected_version="3.2.0", backup_dir=self.root / "backup"), "updated")
        self.assertEqual(component_version(self.installed), (3,2,0))
        self.assertEqual([component_version(p) for p in (self.root / "backup").iterdir()], [(3,1,0)])

    def test_offline_attempt_leaves_component_and_is_not_retried_same_day(self):
        install_component(self.source, self.config)
        def offline(_):
            raise URLError("offline")
        with self.assertRaises(URLError):
            check_if_due(1000, self.stamp, self.config, self.options, self.lock, offline)
        self.assertIsNone(check_if_due(1100, self.stamp, self.config, self.options, self.lock, offline))
        self.assertEqual(component_version(self.installed), (3,1,0))

    def test_no_fetch_before_install_or_when_disabled_and_bad_paths_are_rejected(self):
        def bad(_):
            self.fail("unexpected network read")
        self.assertIsNone(check_if_due(1000, self.stamp, self.config, self.options, self.lock, bad))
        install_component(self.source, self.config)
        self.options.write_text('{"install_x_entities":false}')
        self.assertIsNone(check_if_due(1000, self.stamp, self.config, self.options, self.lock, bad))
        work = self.root / "bad"
        work.mkdir()
        with self.assertRaises(ValueError):
            fetch_update((3,1,0), work, fixture("3.2.0", [{"type":"file", "name":"../out.py"}]))
        self.assertFalse((work / "out.py").exists())

    def test_install_action_rejects_a_missing_token_and_accepts_the_reviewed_version(self):
        import re
        approved = []
        def apply(version):
            approved.append(version)
            return "updated"
        handler = handler_for("staged", "3.1.0", "3.2.0", apply=apply)
        with patch("adapter.INGRESS_GATEWAY", "127.0.0.1"):
            with runtime.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
                thread = threading.Thread(target=server.serve_forever)
                thread.start()
                url = f"http://127.0.0.1:{server.server_port}/"
                try:
                    def act(token, version):
                        body = urlencode(dict(token=token, version=version)).encode()
                        return urlopen(Request(url, data=body), timeout=5)
                    with self.assertRaises(HTTPError) as failure:
                        act("not-the-token", "3.2.0")
                    self.assertEqual(failure.exception.code, 403)
                    self.assertEqual(approved, [])
                    with urlopen(url, timeout=5) as response:
                        page = response.read().decode()
                        token = re.search(r'name="token" value="([^"]+)"', page).group(1)
                    with act(token, "3.2.0") as response:
                        self.assertIn(b"Restart Home Assistant", response.read())
                    self.assertEqual(approved, ["3.2.0"])
                finally:
                    server.shutdown()
                    thread.join()
