"""Synthetic tests for the X Platform-to-Supervisor Core update boundary."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon/x_platform"))
try:
    import adapter
    import runtime_update as update
finally:
    sys.path.pop(0)

OLD, NEW, OTHER = "a" * 40, "b" * 40, "c" * 40
CREATED, LATER = "2026-12-01T12:00:00Z", "2026-12-10T12:00:00Z"
DIGEST = "sha256:" + "d" * 64
RELEASE = {"target_revision": NEW, "digest": DIGEST, "created": LATER}
SOURCE = {"version": "3.2.0", "version_latest": "3.2.0", "build": True,
          "update_available": False, "detached": False, "available": True}


class LocalThread:
    """Run update-job work on demand while still observing enqueue semantics."""
    jobs = []

    def __init__(self, *, target, args, daemon):
        self.target, self.args = target, args

    def start(self):
        self.jobs.append(self)

    def run(self):
        self.target(*self.args)


class UpdatesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name) / "workspace-core-update.json"
        LocalThread.jobs.clear()

    def controller(self, revision=OLD, app=SOURCE, fetch=lambda: RELEASE, rebuild=lambda _: None):
        return update.WorkspaceUpdates((revision, CREATED), self.state, lambda: app,
                                       "synthetic-token", fetch=fetch, rebuild=rebuild, delay=lambda _: None)

    def test_build_identity_uses_the_dockerfile_format(self):
        dockerfile = Path(adapter.__file__).with_name("Dockerfile").read_text()
        line = next(line for line in dockerfile.splitlines() if line.startswith("RUN printf"))
        shell = line.removeprefix("RUN ").split(" > ", 1)[0]
        build_bytes = subprocess.run(["sh", "-ec", shell], capture_output=True, check=True,
                                     env={"CORE_BUILD_REVISION": OLD, "CORE_BUILD_CREATED": CREATED}).stdout
        self.state.write_bytes(build_bytes)
        self.assertEqual(update.build_identity(self.state), (OLD, CREATED))

    def test_checks_are_read_only_and_refuse_equal_or_older_revision(self):
        calls = []
        controller = self.controller(rebuild=calls.append)
        self.assertIsNone(controller.check())
        self.assertEqual(controller.last_checked, 0)
        self.assertEqual(controller.check(True), RELEASE)
        self.assertTrue(controller.newer(RELEASE))
        self.assertFalse(controller.newer({**RELEASE, "target_revision": OLD}))
        self.assertFalse(controller.newer({**RELEASE, "created": "2026-11-01T00:00:00Z"}))
        self.assertEqual(calls, [])
        self.assertFalse(self.state.exists())

    def test_requires_backup_and_prevents_parallel_requests(self):
        controller = self.controller()
        with self.assertRaises(ValueError):
            controller.request(OLD, NEW, DIGEST, False)
        with patch.object(update, "Thread", LocalThread):
            accepted = controller.request(OLD, NEW, DIGEST, True)
            self.assertEqual(accepted["stage"], "checking")
            self.assertEqual(accepted["mode"], "home-assistant-rebuild")
            with self.assertRaises(ValueError):
                controller.request(OLD, NEW, DIGEST, True)
        self.assertEqual(json.loads(self.state.read_text())["stage"], "requested")

    def test_removed_runtime_blocks_updates(self):
        controller = self.controller()
        controller.runtime_enabled = False
        self.assertFalse(controller.public_state()["eligible"])
        with self.assertRaisesRegex(ValueError, "removed"):
            controller.request(OLD, NEW, DIGEST, True)
        self.assertFalse(self.state.exists())

    def test_rebuild_uses_fixed_supervisor_endpoint(self):
        with patch.object(update.LOCAL, "open") as opener:
            context = opener.return_value.__enter__.return_value
            context.status = 200
            context.read.return_value = b'{"result":"ok"}'
            update.rebuild_self("synthetic-token")
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, "http://supervisor/addons/self/rebuild")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), "Bearer synthetic-token")
        self.assertEqual(json.loads(request.data), {"force": False})

    def test_new_app_store_version_and_retagged_digest_block_rebuild(self):
        for bad_app, returned in (
            (dict(SOURCE, update_available=True, version_latest="3.3.0"), RELEASE),
            (dict(SOURCE, detached=True), RELEASE),
            (dict(SOURCE, build=False), RELEASE),
            (SOURCE, dict(RELEASE, digest="sha256:" + "e" * 64)),
        ):
            with self.subTest(bad_app=bad_app, returned=returned):
                calls = []
                controller = self.controller(app=bad_app, fetch=lambda: returned, rebuild=calls.append)
                with patch.object(update, "Thread", LocalThread):
                    controller.request(OLD, NEW, DIGEST, True)
                LocalThread.jobs.pop().run()
                self.assertEqual(controller.public_state()["stage"], "blocked")
                self.assertEqual(calls, [])

    def test_new_build_must_match_reviewed_revision_and_pass_health(self):
        calls = []
        controller = self.controller(rebuild=calls.append)
        with patch.object(update, "Thread", LocalThread):
            controller.request(OLD, NEW, DIGEST, True)
        LocalThread.jobs.pop().run()
        self.assertEqual(calls, ["synthetic-token"])
        self.assertEqual(controller.public_state()["stage"], "interrupted")
        wrong = self.controller(OTHER)
        wrong.on_ready()
        self.assertEqual(wrong.public_state()["stage"], "interrupted")
        new = self.controller(NEW)
        self.assertEqual(new.public_state()["stage"], "checking")
        new.on_ready()
        self.assertEqual(new.public_state()["stage"], "healthy")

    def test_registry_verifies_platform_specific_metadata(self):
        def doc(value):
            blob = json.dumps(value).encode()
            return blob, "sha256:" + sha256(blob).hexdigest()

        config, config_id = doc({"created": LATER, "config": {"Labels": {"org.opencontainers.image.revision": NEW}}})
        manifest, manifest_id = doc({"config": {"digest": config_id}})
        index, index_id = doc({"manifests": [{"digest": manifest_id, "platform": {"os": "linux", "architecture": "arm64"}}]})
        replies = {
            update.TOKEN_URL: b'{"token":"test_token"}',
            update.MANIFESTS + "latest": index,
            update.MANIFESTS + manifest_id: manifest,
            update.BLOBS + config_id: config,
        }

        class Opener:
            def open(self, request, timeout):
                return BytesIO(replies[request.full_url])

        self.assertEqual(update.latest_release(Opener(), lambda: "aarch64"),
                         {"target_revision": NEW, "created": LATER, "digest": index_id})
        replies[update.BLOBS + config_id] += b" "
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            update.latest_release(Opener(), lambda: "aarch64")

    def test_ingress_forms_only_request_reviewed_updates_with_confirmation(self):
        calls, checks = [], []

        def summary(force):
            checks.append(force)
            return {"installed": OLD[:12], "current": OLD, "available": NEW[:12],
                    "status": "Running", "candidate": RELEASE if force else None}

        def apply(current, target, digest, backup):
            if not backup:
                raise ValueError("Confirm backup")
            calls.append((current, target, digest))

        launcher = adapter.handler_for("present", core_summary=summary, core_apply=apply)
        server = adapter.ThreadingHTTPServer(("127.0.0.1", 0), launcher)
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        request = {"workspace_action": "update", "token": "wrong", "current": OLD,
                   "target": NEW, "digest": DIGEST, "backup": "yes"}

        def post(data):
            return urlopen(Request(url, data=urlencode(data).encode()), timeout=3)

        with self.assertRaises(HTTPError) as response:
            post(request)
        self.assertEqual(response.exception.code, 403)

        with patch.object(adapter, "INGRESS_GATEWAY", "127.0.0.1"):
            with urlopen(url, timeout=3) as response:
                self.assertRegex(response.read().decode(), r'class="workspace-update" style="display:\s*none')
            with urlopen(url + "?workspace_check=1", timeout=3) as response:
                page = response.read().decode()
            self.assertRegex(page, r'class="workspace-update" style="display:\s*inline-block')
            request["token"] = re.search(r'name="token" value="([^"]+)"', page).group(1)
            with self.assertRaises(HTTPError) as response:
                post(dict(request, backup="no"))
            self.assertEqual(response.exception.code, 409)
            with post(request) as response:
                self.assertEqual(response.status, 202)
            self.assertEqual(calls, [(OLD, NEW, DIGEST)])
        self.assertIn(True, checks)


class LifecycleIngressTests(unittest.TestCase):
    def test_remove_and_install_routes_require_ingress_token_confirmation_and_exact_fields(self):
        calls = []
        removed = False

        def summary(_force):
            return {"status": "Not installed" if removed else "Running",
                    "action": "install" if removed else "remove"}

        def change(action):
            nonlocal removed
            calls.append(action)
            removed = action == "remove"

        server = adapter.ThreadingHTTPServer(("127.0.0.1", 0),
            adapter.handler_for("present", core_summary=summary, core_lifecycle=change))
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        self.addCleanup(server.server_close)
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        request = {"workspace_action": "remove", "token": "wrong", "confirmation": "yes"}

        def post(data):
            return urlopen(Request(url, data=urlencode(data).encode()), timeout=3)

        with self.assertRaises(HTTPError) as response:
            post(request)
        self.assertEqual(response.exception.code, 403)

        with patch.object(adapter, "INGRESS_GATEWAY", "127.0.0.1"):
            with urlopen(url, timeout=3) as response:
                page = response.read().decode()
            self.assertRegex(page, r'class="workspace-update workspace-remove" style="display:\s*inline-block')
            request["token"] = re.search(r'name="workspace_action" value="remove".*?name="token" value="([^"]+)"', page, re.S).group(1)
            for data, code in ((dict(request, token="wrong"), 403),
                               (dict(request, extra="bad"), 403),
                               (dict(request, confirmation="no"), 409)):
                with self.assertRaises(HTTPError) as response:
                    post(data)
                self.assertEqual(response.exception.code, code)
            self.assertEqual(calls, [])
            with post(request) as response:
                self.assertEqual(response.status, 202)
                page = response.read().decode()
            self.assertIn("Not installed", page)
            self.assertRegex(page, r'class="workspace-update workspace-remove" style="display:\s*none')
            install_token = re.search(r'name="workspace_action" value="install".*?name="token" value="([^"]+)"', page, re.S).group(1)
            with post(dict(request, workspace_action="install", token=install_token)) as response:
                self.assertEqual(response.status, 202)
            self.assertEqual(calls, ["remove", "install"])

if __name__ == "__main__":
    unittest.main()

