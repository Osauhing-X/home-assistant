"""Supervise the ingress launcher and unprivileged bundled Workspace Core."""

import json
import os
from pathlib import Path
import signal
import shutil
import stat
import socket
import subprocess
from threading import Event, Lock, Thread
from functools import lru_cache
from time import monotonic, sleep, time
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
# Core's own shutdown allows up to 30s for jobs and another 5s for
# HTTP drain. Only escalate after that grace period has elapsed.
CORE_STOP_GRACE = 40
CORE_KILL_GRACE = 5
CORE_STOP_POLL = 0.1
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
            if stop.is_set() or process.poll() is not None:
                return
            if not ready.is_set():
                try:
                    on_ready()
                except OSError:
                    print("Could not save Workspace Core update status.")
                ready.set()
            if stop.is_set() or process.poll() is not None:
                return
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


def live_core_groups(session):
    """Return all non-zombie process groups in the isolated Core session.

    Popen uses start_new_session=True. The session remains identifiable
    while any member survives, even if its original leader has exited.
    /proc belongs to the add-on's PID namespace; never enumerate or signal HA.
    """
    if type(session) is not int or session <= 1 or session == os.getsid(0):
        raise ValueError("Not a separate Workspace session.")
    groups = set()
    for entry in Path("/proc").iterdir():
        if not entry.name.isascii() or not entry.name.isdigit():
            continue
        try:
            raw = (entry / "stat").read_bytes()
        except (FileNotFoundError, ProcessLookupError):
            # A process can exit between enumeration and stat.
            continue
        # The command name may contain whitespace and parentheses. The
        # remaining fields start at state, ppid, pgrp and session.
        _, delimiter, tail = raw.rpartition(b") ")
        fields = tail.split()
        if not delimiter or len(fields) < 4:
            raise ValueError("Could not verify Workspace process membership.")
        state, _, group, member_session = fields[:4]
        if int(member_session) != session or state in {b"Z", b"X", b"x"}:
            continue
        group = int(group)
        if group <= 1 or group == os.getpgrp():
            raise ValueError("Not a separate Workspace process group.")
        groups.add(group)
    return groups


class CoreRuntime:
    """Manage the embedded instance without touching its dedicated data mount.

    The official image's filesystem remains part of X Platform. A private,
    persistent marker makes removing the instance survive restarts/rebuilds.
    Reinstalling reuses the bundled build and preserved Workspace data.
    """

    def __init__(self, marker, updates, identity, updater, integration_available, shutdown):
        self.marker = marker
        self.updates = updates
        self.identity = identity
        self.updater = updater
        self.integration_available = integration_available
        self.shutdown = shutdown
        self.lock = Lock()
        self.process = None
        self.controller = None
        self.controller_thread = None
        self.ready = Event()
        self.monitor_stop = Event()
        # A malformed or dangling marker must not silently restart Workspace.
        self.disabled = marker.is_symlink() or marker.exists()
        self.removal_persisted = self.disabled
        self.updates.runtime_enabled = not self.disabled

    def alive(self):
        return self.process is not None and self.process.poll() is None

    def _start(self):
        if self.shutdown.is_set():
            raise ValueError("X Platform is stopping.")
        if self.process is not None:
            raise ValueError("The previous Workspace session needs cleanup.")
        self.ready = Event()
        self.monitor_stop = Event()
        self.process = start_core(self.identity, self.updater)
        try:
            if self.updater:
                self.controller = socket_server(CORE_ROOT, self.process, self.updates, CORE_UID, CORE_GID)
                self.controller_thread = Thread(target=self.controller.serve_forever, daemon=True)
                self.controller_thread.start()
            process, monitor_stop = self.process, self.monitor_stop
            Thread(target=detect_startup,
                   args=(process, monitor_stop, self.ready, self.integration_available,
                         lambda: self.updates.on_ready(
                             lambda: not monitor_stop.is_set() and process.poll() is None)),
                   daemon=True).start()
        except (OSError, ValueError, KeyError, RuntimeError) as error:
            self._stop()
            if isinstance(error, (KeyError, RuntimeError)):
                raise ValueError("Workspace runtime controller could not start.") from error
            raise

    def _wait_for_session(self, sig, grace):
        """Signal and verify the whole Core session, not just its leader."""
        process = self.process
        session = process.pid
        deadline = monotonic() + grace
        signalled = set()
        while True:
            leader_alive = process.poll() is None
            groups = set(live_core_groups(session))
            if not leader_alive and not groups:
                return True
            if leader_alive:
                # The Popen leader starts its own group before executing
                # Core. A concurrently exiting leader may be absent from
                # /proc; its live group must still receive the signal.
                groups.add(session)
            for group in groups:
                if sig == signal.SIGTERM and group in signalled:
                    continue
                try:
                    os.killpg(group, sig)
                except ProcessLookupError:
                    pass
                signalled.add(group)
            remaining = deadline - monotonic()
            if remaining <= 0:
                return False
            pause = min(CORE_STOP_POLL, remaining)
            if leader_alive:
                try:
                    process.wait(timeout=pause)
                except subprocess.TimeoutExpired:
                    pass
            else:
                sleep(pause)

    def _stop(self):
        self.monitor_stop.set()
        self.ready.clear()
        if self.controller is not None:
            # shutdown() requires a running serve_forever thread. A failed
            # controller-thread startup must not deadlock cleanup.
            if self.controller_thread is not None and self.controller_thread.is_alive():
                self.controller.shutdown()
            self.controller.server_close()
            self.controller = self.controller_thread = None
        if self.process is None:
            return
        try:
            if (not self._wait_for_session(signal.SIGTERM, CORE_STOP_GRACE)
                    and not self._wait_for_session(signal.SIGKILL, CORE_KILL_GRACE)):
                raise ValueError("Workspace process session did not stop.")
        except OSError as error:
            raise ValueError("Workspace process cleanup could not be verified.") from error
        # Keep the Popen/session identity on every failed cleanup. Remove
        # remains retryable and Install cannot start a second Core instance.
        self.process = None

    def start_initial(self):
        with self.lock:
            if not self.disabled:
                self._start()

    def _sync_parent(self):
        directory = os.open(self.marker.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def _persist_removed(self):
        if not self.marker.is_symlink() and not self.marker.exists():
            with self.marker.open("x") as marker:
                marker.write("removed\n")
                marker.flush()
                os.fsync(marker.fileno())
        self._sync_parent()
        self.removal_persisted = True

    def change(self, action):
        # Serialize lifecycle and update requests from both ingress and Core.
        # The updater acquires its own lock before checking runtime_enabled.
        with self.lock, self.updates.lock:
            if self.shutdown.is_set() or self.updates.record["stage"] in {"requested", "installing"}:
                raise ValueError("Workspace Core has a pending update or X Platform is stopping.")
            if action == "remove":
                if not self.disabled or not self.removal_persisted:
                    # Disable durably first, so an interrupted removal cannot
                    # resurrect the instance on an unexpected add-on restart.
                    try:
                        self._persist_removed()
                    finally:
                        if self.marker.is_symlink() or self.marker.exists():
                            self.disabled = True
                            self.updates.runtime_enabled = False
                self._stop()
            elif action == "install":
                if not self.disabled or not self.removal_persisted or self.process is not None:
                    raise ValueError("Remove the current instance before reinstalling.")
                if (self.marker.is_symlink() or not self.marker.is_file()
                        or self.marker.read_text() != "removed\n"):
                    raise ValueError("The Workspace removal marker needs review.")
                self._start()
                try:
                    self.marker.unlink()
                    self.removal_persisted = False
                    self._sync_parent()
                except OSError:
                    # Restore the removal marker before cleanup. If stopping
                    # the newly started Core fails, the marker must survive
                    # so an unexpected add-on restart cannot start another.
                    self.removal_persisted = False
                    try:
                        self._persist_removed()
                    finally:
                        self._stop()
                    raise
                self.disabled = False
                self.updates.runtime_enabled = True
            else:
                raise ValueError("Unknown Workspace lifecycle action.")

    def phase(self):
        with self.lock:
            if self.disabled:
                # A dead leader is not proof that its session has stopped.
                return "Removal pending" if self.process is not None or not self.removal_persisted else "Not installed"
            if not self.alive():
                return "Stopped"
            return "Running" if self.ready.is_set() and is_ready() else "Starting"

    def close(self):
        with self.lock:
            self._stop()


def main():
    status, installed, available = prepare_components()
    stop = Event()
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

    identity = build_identity(BUILD_ID)
    updates = WorkspaceUpdates(identity, Path("/data/workspace-core-update.json"),
                               read_app_info, os.environ.get("SUPERVISOR_TOKEN"), status_info=app_info)
    try:
        updater = all(identity) and CONTROLLER_MARKER.is_file() and CONTROLLER_MARKER.read_text() == "1\n"
    except OSError:
        updater = False
    lifecycle = CoreRuntime(Path("/data/workspace-core-removed"), updates, identity, updater,
                            installed != "—" and status not in {"disabled", "conflict", "error"}, stop)
    try:
        lifecycle.start_initial()
    except (OSError, ValueError, KeyError) as error:
        print(f"Workspace Core could not start: {error}")

    def core_phase():
        return lifecycle.phase()

    def core_status():
        return {
            "Stopped": "Workspace Core is stopped. Check the X Platform app log.",
            "Running": "Workspace Core is running inside X Platform.",
            "Starting": "Workspace Core is starting or is temporarily unavailable.",
            "Not installed": "Workspace Core has been removed. The saved Workspace data is retained.",
            "Removal pending": "Workspace Core could not yet be stopped. Retry removal.",
        }[core_phase()]

    def core_summary(force):
        phase = core_phase()
        if phase in {"Not installed", "Removal pending"}:
            return {"installed": "—" if phase == "Not installed" else identity[0][:12] or "Not recorded",
                    "available": identity[0][:12] or "Embedded build", "status": phase,
                    "hint": "", "action": "install" if phase == "Not installed" else "remove"}
        candidate = updates.check(force)
        state = updates.public_state()
        stage = state["stage"]
        with updates.lock:
            can_remove = updates.record["stage"] not in {"requested", "installing"}
        result = {
            "installed": identity[0][:12] or "Not recorded",
            "current": identity[0],
            "available": candidate["target_revision"][:12] if candidate else
                         ("Not verified" if updates.last_checked else "Not checked"),
            "status": phase,
            "action": "remove" if can_remove else "",
            "hint": "",
            "candidate": candidate if updates.newer(candidate) and state["eligible"] and stage not in
                         {"checking", "installing"} else None,
        }
        if stage in {"checking", "installing"}:
            result["hint"] = "Home Assistant is checking or rebuilding X Platform. Return here after it restarts."
        elif stage == "healthy" and phase == "Running":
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

    def request_shutdown(*_):
        stop.set()

    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)
    try:
        with ThreadingHTTPServer(("0.0.0.0", 8099), handler_for(status, installed, available, core_status, core_link,
                                                                    versions=update_status, apply=apply_update,
                                                                    core_summary=core_summary, core_apply=updates.request,
                                                                    core_lifecycle=lifecycle.change)) as launcher:
            launcher.timeout = 1
            while not stop.is_set():
                launcher.handle_request()
    finally:
        stop.set()
        lifecycle.close()


if __name__ == "__main__":
    main()
