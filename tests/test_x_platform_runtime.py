import importlib.util
import json
from pathlib import Path
import sys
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

if __name__ == "__main__":
    unittest.main()
