import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "addon/x_platform"
sys.path.insert(0, str(APP))
try:
    spec = importlib.util.spec_from_file_location("x_platform_runtime", APP / "runtime.py")
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
finally:
    sys.path.remove(str(APP))

class RuntimeTests(unittest.TestCase):
    def test_workspace_receives_only_expected_environment(self):
        with patch.dict(runtime.os.environ, {
            "SUPERVISOR_TOKEN": "synthetic",
            "HASSIO_TOKEN": "synthetic",
            "HA_TOKEN": "synthetic",
            "CORE_BUILD_REVISION": "test",
        }, clear=True):
            env = runtime.core_environment()
        self.assertEqual(env["CORE_DATA_PATH"], "/data")
        self.assertEqual(env["WORKSPACE_HOST_PLATFORM"], "home-assistant")
        self.assertEqual(env["CORE_BUILD_REVISION"], "test")
        self.assertFalse(any("TOKEN" in key for key in env))

    def test_discovery_only_sends_coordinates_after_explicit_runtime_readiness(self):
        with patch.object(runtime.HTTP, "open") as opener:
            response = opener.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"result":"ok","data":{}}'
            self.assertTrue(runtime.publish_discovery("synthetic", "81aa81c8-x-platform"))
        req = opener.call_args.args[0]
        self.assertEqual(req.full_url, "http://supervisor/discovery")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.headers["Authorization"], "Bearer synthetic")
        self.assertEqual(json.loads(req.data), {
            "service": "extaas_com", "config": {"host": "81aa81c8-x-platform", "port": 3000},
        })

    def test_supervisor_reports_real_mapped_port_or_none(self):
        with patch.dict(runtime.os.environ, {"SUPERVISOR_TOKEN": "synthetic"}, clear=True):
            with patch.object(runtime.LOCAL, "open") as opener:
                response = opener.return_value.__enter__.return_value
                response.read.return_value = b'{"result":"ok","data":{"network":{"3000/tcp":4012},"options":{"secret":"not returned"}}}'
                self.assertEqual(runtime.mapped_core_port(runtime.read_app_info()), 4012)
                self.assertNotIn("options", runtime.read_app_info())
                for value in (None, True, 99999, "4012"):
                    response.read.return_value = json.dumps({"result":"ok","data":{"network":{"3000/tcp":value}}}).encode()
                    self.assertIsNone(runtime.mapped_core_port(runtime.read_app_info()))
        self.assertEqual(opener.call_args.args[0].full_url, "http://supervisor/addons/self/info")

    def test_core_health_rejects_non_core_and_large_responses(self):
        with patch.object(runtime.HTTP, "open") as opener:
            response = opener.return_value.__enter__.return_value
            response.status = 200
            for body, ready in ((b'{"ok":true,"service":"workspace-core"}', True),
                                (b'{"ok":true}', False), (b' ' * 4097, False)):
                response.read.return_value = body
                self.assertEqual(runtime.is_ready(), ready)


class LifecycleTests(unittest.TestCase):
    class Process:
        def __init__(self, pid):
            self.pid = pid
            self.returncode = None
        def poll(self):
            return self.returncode
        def wait(self, timeout):
            self.returncode = 0
            return 0

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.marker = self.root / "workspace-core-removed"
        self.data = self.root / "workspace-data"
        self.data.mkdir()
        (self.data / "example").write_text("preserved")
        self.updates = SimpleNamespace(lock=Lock(), record={"stage": "idle"}, on_ready=lambda *_: None)

    def runtime(self):
        return runtime.CoreRuntime(self.marker, self.updates, ("r", "c"), False, False, Event())

    def test_confirmed_remove_persists_across_restart_and_install_reuses_data(self):
        first, second = self.Process(101), self.Process(102)
        lifecycle = self.runtime()
        with patch.object(runtime, "start_core", side_effect=[first, second]) as start, \
                patch.object(runtime, "Thread"), patch.object(runtime.os, "killpg") as kill:
            lifecycle.start_initial()
            self.assertEqual(lifecycle.phase(), "Starting")
            lifecycle.change("remove")
            kill.assert_called_once_with(101, runtime.signal.SIGTERM)
            self.assertEqual(lifecycle.phase(), "Not installed")
            self.assertFalse(self.updates.runtime_enabled)
            self.assertEqual(self.marker.read_text(), "removed\n")
            restarted = self.runtime()
            restarted.start_initial()
            start.assert_called_once()
            self.assertEqual(restarted.phase(), "Not installed")
            restarted.change("install")
            self.assertEqual(start.call_count, 2)
            self.assertFalse(self.marker.exists())
            self.assertTrue(self.updates.runtime_enabled)
            self.assertEqual(restarted.phase(), "Starting")
            self.assertEqual((self.data / "example").read_text(), "preserved")
            restarted.close()

    def test_busy_rebuild_refused_and_failed_reinstall_keeps_marker(self):
        lifecycle = self.runtime()
        with patch.object(runtime, "start_core", side_effect=ValueError("broken storage")):
            for stage in ("requested", "installing"):
                self.updates.record["stage"] = stage
                with self.assertRaises(ValueError):
                    lifecycle.change("remove")
                self.assertFalse(self.marker.exists())
            self.updates.record["stage"] = "checking"  # startup health hasn't recovered
            lifecycle.change("remove")  # not an active rebuild
            self.assertTrue(self.marker.exists())
            with self.assertRaisesRegex(ValueError, "broken storage"):
                lifecycle.change("install")
            self.assertEqual(lifecycle.phase(), "Not installed")
            self.assertFalse(self.updates.runtime_enabled)
            self.assertEqual((self.data / "example").read_text(), "preserved")

    def test_malformed_marker_does_not_restart_or_get_deleted(self):
        self.marker.symlink_to(self.data / "example")
        lifecycle = self.runtime()
        with patch.object(runtime, "start_core") as start:
            lifecycle.start_initial()
            start.assert_not_called()
            self.assertEqual(lifecycle.phase(), "Not installed")
            with self.assertRaises(ValueError):
                lifecycle.change("install")
            self.assertTrue(self.marker.is_symlink())
            self.assertEqual((self.data / "example").read_text(), "preserved")

if __name__ == "__main__":
    unittest.main()

