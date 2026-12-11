"""Supervise the ingress launcher and unprivileged bundled Workspace Core."""

import json
import os
from pathlib import Path
import signal
import shutil
import stat
import socket
import subprocess
from threading import Event, Thread
from functools import lru_cache
from time import monotonic, time
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from adapter import DOMAIN, ThreadingHTTPServer, handler_for, install_component, prepare_components, component_version, version_label, workspace_link
from x_entities_updates import check_if_due
from runtime_update import LOCAL, SOCKET, WorkspaceUpdates, build_identity, socket_server

CORE_ROOT = Path("/srv/workspace")
DATA = CORE_ROOT / "data"
BUILD_ID = Path(__file__).with_name("workspace-build.txt")
CONTROLLER_MARKER = CORE_ROOT / "app/runtime/x-platform-rebuild-v1"
CORE_UID = CORE_GID = 1000
CORE_PORT = 3000
HEALTH_URL = f"http://127.0.0.1:{CORE_PORT}/health"
SUPERVISOR_DISCOVERY_URL = "http://supervisor/discovery"
SUPERVISOR_APP_INFO_URL = "http://supervisor/addons/self/info"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = build_opener(NoRedirect())


def core_environment(identity=None, updater=False):
    # Keep HA credentials and app options out of the Workspace process.
    safe = {key: os.environ[key] for key in ("TZ", "LANG", "CORE_BUILD_REVISION", "CORE_BUILD_CREATED") if key in os.environ}
    if identity and all(identity):
        safe.update(CORE_BUILD_REVISION=identity[0], CORE_BUILD_CREATED=identity[1])
    if updater:
        safe["CORE_UPDATER_SOCKET"] = SOCKET
    return {
        **safe, "PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/data", "NODE_ENV": "production",
        "WORKSPACE_HOST_PLATFORM": "home-assistant", "CORE_DATA_PATH": "/data",
        "HOST": "0.0.0.0", "PORT": str(CORE_PORT),
    }


def start_core(identity=None, updater=False):
    mounts = Path("/proc/self/mountinfo").read_text().splitlines()
    if DATA.is_symlink() or not DATA.is_dir() or not any(line.split()[4] == str(DATA) for line in mounts):
        raise ValueError("The dedicated Workspace storage mount is missing.")
    DATA.chmod(0o700)
    os.chown(DATA, CORE_UID, CORE_GID)

    # Docker supplies these to the outer container; copy only its network
    # configuration into Core's own root. Do not copy options or tokens.
    for name in ("hosts", "hostname", "resolv.conf"):
        destination = CORE_ROOT / "etc" / name
        if destination.is_symlink():
            destination.unlink()
        shutil.copyfile(Path("/etc") / name, destination)
        destination.chmod(0o644)

    dev = CORE_ROOT / "dev"
    dev.mkdir(exist_ok=True)
    for name, mode, major, minor in (("null", 0o666, 1, 3), ("urandom", 0o444, 1, 9), ("random", 0o444, 1, 8)):
        target = dev / name
        if not target.exists():
            os.mknod(target, stat.S_IFCHR | mode, os.makedev(major, minor))
            target.chmod(mode)
        else:
            info = target.lstat()
            if not stat.S_ISCHR(info.st_mode) or info.st_rdev != os.makedev(major, minor):
                raise ValueError("Workspace runtime contains an unexpected device.")

    return subprocess.Popen(
        ["/bin/busybox", "chroot", str(CORE_ROOT), "/sbin/su-exec", "node:node", "/bin/sh", "-ec",
         "cd /app && exec /usr/local/bin/workspace-core node --require /etc/x-platform-core-guard.cjs runtime/core-server.js"],
        cwd="/", env=core_environment(identity, updater), stdin=subprocess.DEVNULL, start_new_session=True,
    )


def is_ready():
    try:
        with HTTP.open(HEALTH_URL, timeout=2) as response:
            data = response.read(4097)
            if len(data) > 4096:
                return False
            body = json.loads(data)
            return response.status == 200 and isinstance(body, dict) and body.get("ok") is True and body.get("service") == "workspace-core"
    except (OSError, ValueError):
        return False


def read_app_info():
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        return {}
    req = Request(SUPERVISOR_APP_INFO_URL, headers={"Authorization": f"Bearer {token}"})
    try:
        with LOCAL.open(req, timeout=2) as response:
            payload = response.read(65537)
        if len(payload) > 65536:
            return {}
        info = json.loads(payload)["data"]
        # Retain only fields used by the launcher. App info can contain secrets.
        keys = ("network", "version", "version_latest", "build", "detached", "update_available", "available")
        return {key: info[key] for key in keys if key in info}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


@lru_cache(maxsize=1)
def _app_info_for_bucket(_bucket):
    return read_app_info()


def app_info():
    return _app_info_for_bucket(int(monotonic() // 10))


def mapped_core_port(info=None):
    if info is None:
        info = app_info()
    network = info.get("network")
    port = network.get(f"{CORE_PORT}/tcp") if isinstance(network, dict) else None
    return port if type(port) is int and 1 <= port <= 65535 else None


def publish_discovery(token, host):
    """Send only non-secret connection coordinates to Supervisor."""
    request = Request(
        SUPERVISOR_DISCOVERY_URL,
        data=json.dumps({"service": DOMAIN, "config": {"host": host, "port": CORE_PORT}}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with HTTP.open(request, timeout=5) as response:
        result = json.loads(response.read(4097))
        return response.status == 200 and isinstance(result, dict) and result.get("result") == "ok"


def detect_startup(process, stop, ready, integration_available, on_ready=lambda: None):
    token = os.environ.get("SUPERVISOR_TOKEN")
    published = False
    while not stop.is_set() and process.poll() is None:
        if is_ready():
            if not ready.is_set():
                try:
                    on_ready()
                except OSError:
                    print("Could not save Workspace Core update status.")
                ready.set()
            if token and integration_available and not published:
                try:
                    published = publish_discovery(token, socket.gethostname())
                except (URLError, ValueError):
                    # Supervisor can come up after us. Never log the token.
                    pass
                if published:
                    print("X Entities discovery sent to Home Assistant.")
            if published or not token or not integration_available:
                return
        stop.wait(10)


def main():
    status, installed, available = prepare_components()
    stop, ready = Event(), Event()
    config = Path("/homeassistant")
    options = Path("/data/options.json")
    lock = Path("/data/x-entities-install.lock")
    installed_path = config / "custom_components" / DOMAIN
    staged = installed_path / "new_version"
    stamp = Path("/data/x-entities-last-check")
    applied = Event()

    def watch_updates():
        while not stop.is_set():
            try:
                check_if_due(time(), stamp, config, options, lock)
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                print(f"X Entities update check unavailable ({type(error).__name__}).")
            stop.wait(60 if not stamp.exists() else 300)

    def update_status():
        if status in {"disabled", "conflict", "error"}:
            return status, installed, available
        current = version_label(installed_path)
        candidate = version_label(staged)
        try:
            if (staged / ".x-platform-stage").is_file() and component_version(staged) > component_version(installed_path):
                return "staged", current, candidate
        except (OSError, ValueError):
            pass
        if applied.is_set():
            return "updated", current, current
        return ("installed" if status == "installed" else "present"), current, current

    def apply_update(version):
        if update_status()[0] != "staged":
            return "present"
        result = install_component(staged, config, lock_path=lock, allow_initial_install=False,
                                   apply_updates=True, expected_version=version,
                                   backup_dir=Path("/data/x-entities-backups"))
        if result == "updated":
            applied.set()
        return result

    if status not in {"disabled", "conflict", "error"}:
        Thread(target=watch_updates, daemon=True).start()

    core = controller = None
    identity = build_identity(BUILD_ID)
    updates = WorkspaceUpdates(identity, Path("/data/workspace-core-update.json"),
                               read_app_info, os.environ.get("SUPERVISOR_TOKEN"), status_info=app_info)
    try:
        updater = all(identity) and CONTROLLER_MARKER.is_file() and CONTROLLER_MARKER.read_text() == "1\n"
    except OSError:
        updater = False
    try:
        core = start_core(identity, updater)
        if updater:
            controller = socket_server(CORE_ROOT, core, updates, CORE_UID, CORE_GID)
            Thread(target=controller.serve_forever, daemon=True).start()
    except (OSError, ValueError, KeyError) as error:
        print(f"Workspace Core could not start: {error}")

    def core_phase():
        if core is None or core.poll() is not None:
            return "Stopped"
        return "Running" if ready.is_set() and is_ready() else "Starting"

    def core_status():
        return {
            "Stopped": "Workspace Core is stopped. Check the X Platform app log.",
            "Running": "Workspace Core is running inside X Platform.",
            "Starting": "Workspace Core is starting or is temporarily unavailable.",
        }[core_phase()]

    def core_summary(force):
        candidate = updates.check(force)
        state = updates.public_state()
        stage = state["stage"]
        result = {
            "installed": identity[0][:12] or "Not recorded",
            "current": identity[0],
            "available": candidate["target_revision"][:12] if candidate else
                         ("Not verified" if updates.last_checked else "Not checked"),
            "status": core_phase(),
            "hint": "",
            "candidate": candidate if updates.newer(candidate) and state["eligible"] and stage not in
                         {"checking", "installing"} else None,
        }
        if stage in {"checking", "installing"}:
            result["hint"] = "Home Assistant is checking or rebuilding X Platform. Return here after it restarts."
        elif stage == "healthy":
            result["hint"] = "The reviewed Workspace Core build is running."
        elif stage in {"failed", "interrupted", "blocked"}:
            result["hint"] = "The last update was not verified. Check the X Platform app log before trying again."
        elif not candidate and updates.last_checked:
            result["hint"] = "Could not check the official Workspace Core release. Try again."
        elif not identity[0]:
            result["hint"] = "This installation did not record its Core build. Install a newer X Platform version first."
        elif updates.newer(candidate) and not state["eligible"]:
            result["hint"] = "Home Assistant cannot rebuild this app version. Check for an X Platform update in Home Assistant."
        elif force and candidate:
            result["hint"] = "An update is available." if updates.newer(candidate) else "No newer Workspace Core build was found."
        return result

    def core_link(headers):
        if core_phase() != "Running":
            return ""
        return workspace_link(headers, mapped_core_port())

    if core is not None:
        Thread(target=detect_startup, args=(core, stop, ready, installed != "—" and status not in {"disabled", "conflict", "error"},
                                            updates.on_ready), daemon=True).start()

    def request_shutdown(*_):
        stop.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)
    try:
        with ThreadingHTTPServer(("0.0.0.0", 8099), handler_for(status, installed, available, core_status, core_link,
                                                                    versions=update_status, apply=apply_update,
                                                                    core_summary=core_summary, core_apply=updates.request)) as launcher:
            launcher.timeout = 1
            while not stop.is_set():
                launcher.handle_request()
    finally:
        stop.set()
        if controller is not None:
            controller.shutdown()
            controller.server_close()
        if core is not None and core.poll() is None:
            os.killpg(core.pid, signal.SIGTERM)
            try:
                core.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(core.pid, signal.SIGKILL)
                core.wait()


if __name__ == "__main__":
    main()
