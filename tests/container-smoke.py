"""Docker acceptance inside an offline, synthetic X Platform container."""
import json
from pathlib import Path
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

for _ in range(180):
    try:
        with urlopen("http://127.0.0.1:3000/health", timeout=2) as response:
            body = json.load(response)
            if response.status == 200 and isinstance(body, dict) and body.get("ok") is True and body.get("service") == "workspace-core":
                break
    except (URLError, ValueError):
        pass
    time.sleep(0.5)
else:
    raise AssertionError("Embedded Core did not become healthy")

with urlopen("http://127.0.0.1:3000/login", timeout=5) as response:
    assert response.status == 200
for _ in range(30):
    try:
        with urlopen("http://127.0.0.1:8099/", timeout=2):
            raise AssertionError("Launcher must reject direct access")
    except HTTPError as error:
        assert error.code == 403
        break
    except URLError:
        time.sleep(0.5)
else:
    raise AssertionError("Launcher did not start")

for proc in Path("/proc").iterdir():
    if not proc.name.isdecimal():
        continue
    try:
        command = (proc / "cmdline").read_bytes().split(b"\0")
        if b"runtime/core-server.js" in command:
            break
    except OSError:
        pass
else:
    raise AssertionError("Core process not found")

status = (proc / "status").read_text()
assert next(line for line in status.splitlines() if line.startswith("Uid:")).split()[1] == "1000"
assert (proc / "root").resolve() == Path("/srv/workspace")
env = (proc / "environ").read_bytes().split(b"\0")
assert b"WORKSPACE_HOST_PLATFORM=home-assistant" in env
assert not any(item.startswith((b"SUPERVISOR_TOKEN=", b"HASSIO_TOKEN=")) for item in env)
assert Path("/homeassistant/custom_components/extaas_com/manifest.json").exists()
assert Path("/homeassistant/isolated-test.txt").read_text().strip() == "synthetic-fixture"
marker = Path("/srv/workspace/data/.x-platform-acceptance")
if sys.argv[1:] == ["after-restart"]:
    assert marker.read_text() == "synthetic-persistence"
else:
    marker.write_text("synthetic-persistence")
print("Embedded Workspace, X Entities copy, isolation, restart and persistent data accepted.")
