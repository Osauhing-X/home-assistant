"""Workspace Core release checks and the bounded HA Supervisor rebuild handshake."""

import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import platform
import re
import socket
import socketserver
import struct
from datetime import datetime, timezone
from threading import Lock, Thread
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

REBUILD = "http://supervisor/addons/self/rebuild"
REGISTRY = "https://ghcr.io"
TOKEN_URL = REGISTRY + "/token?service=ghcr.io&scope=repository:osauhing-x/workspace-core:pull"
MANIFESTS = REGISTRY + "/v2/osauhing-x/workspace-core/manifests/"
BLOBS = REGISTRY + "/v2/osauhing-x/workspace-core/blobs/"
ACCEPT = ", ".join((
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
))
REVISION = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
MODE = "home-assistant-rebuild"
SOCKET = "/run/x-platform-core-updater.sock"
BUSY = {"requested", "installing", "checking"}
IDLE = {"stage": "idle"}
STAGES = BUSY | {"idle", "healthy", "failed", "blocked", "interrupted"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


NO_REDIRECT = build_opener(NoRedirect())
# Supervisor credentials must not go through an environment-configured proxy.
LOCAL = build_opener(NoRedirect(), ProxyHandler({}))


def utcnow():
    return datetime.now(timezone.utc)


def timestamp(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 64:
        raise ValueError("Invalid timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Invalid timestamp")
    return parsed.astimezone(timezone.utc)


def valid(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def build_identity(path):
    try:
        revision, created = path.read_text().splitlines()
        timestamp(created)
        if valid(REVISION, revision):
            return revision, created
    except (OSError, ValueError):
        pass
    return "", ""


def registry_json(opener, url, headers=None, *, blob=False, expected=None):
    """Read only fixed registry metadata, validating content-addressed documents."""
    request = Request(url, headers=headers or {})
    try:
        response = opener.open(request, timeout=5)
    except HTTPError as error:
        with error:
            location = error.headers.get("Location", "")
            parsed = urlsplit(location)
            if (not blob or error.code not in {302, 303, 307, 308} or
                    parsed.scheme != "https" or parsed.netloc != "pkg-containers.githubusercontent.com"):
                raise
            # The signed CDN URL is accepted only from GHCR, and receives no token.
        response = opener.open(Request(location), timeout=5)
    with response:
        body = response.read(2 * 1024 * 1024 + 1)
    if len(body) > 2 * 1024 * 1024:
        raise ValueError("Release metadata is too large")
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    if expected is not None and digest != expected:
        raise ValueError("Release digest mismatch")
    value = json.loads(body)
    if not isinstance(value, dict):
        raise ValueError("Invalid release metadata")
    return value, digest


def latest_release(opener=NO_REDIRECT, machine=platform.machine):
    auth, _ = registry_json(opener, TOKEN_URL)
    token = auth.get("token")
    if not isinstance(token, str) or not re.fullmatch(r"[a-zA-Z0-9_.=+/-]{1,20000}", token):
        raise ValueError("Invalid registry authentication response")
    headers = {"Authorization": f"Bearer {token}", "Accept": ACCEPT}
    manifest, digest = registry_json(opener, MANIFESTS + "latest", headers)
    if "manifests" in manifest:
        architecture = {"x86_64": "amd64", "aarch64": "arm64"}.get(machine())
        if not architecture:
            raise ValueError("Unsupported architecture")
        matches = [item["digest"] for item in manifest["manifests"]
                   if item.get("platform", {}).get("os") == "linux"
                   and item.get("platform", {}).get("architecture") == architecture
                   and valid(DIGEST, item.get("digest"))]
        if len(matches) != 1:
            raise ValueError("No matching Workspace release")
        manifest, _ = registry_json(opener, MANIFESTS + matches[0], headers, expected=matches[0])
    config_digest = manifest["config"]["digest"]
    if not valid(DIGEST, config_digest):
        raise ValueError("Invalid Workspace release configuration")
    config, _ = registry_json(opener, BLOBS + config_digest, headers, blob=True, expected=config_digest)
    target = config["config"]["Labels"]["org.opencontainers.image.revision"]
    created = config["created"]
    if not valid(REVISION, target):
        raise ValueError("Workspace release revision missing")
    timestamp(created)
    return {"target_revision": target, "digest": digest, "created": created}


def rebuild_self(token):
    request = Request(REBUILD, data=b'{"force":false}', method="POST",
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with LOCAL.open(request, timeout=1800) as response:
        result = json.loads(response.read(4097))
        if response.status != 200 or result.get("result") != "ok":
            raise ValueError("Supervisor rejected the X Platform rebuild")


class WorkspaceUpdates:
    def __init__(self, identity, state_path, app_info, token, *, fetch=latest_release,
                 rebuild=rebuild_self, delay=sleep, status_info=None):
        self.revision, self.created = identity
        self.path = state_path
        self.app_info = app_info
        self.status_info = status_info or app_info
        self.token = token
        self.fetch = fetch
        self.rebuild = rebuild
        self.delay = delay
        self.lock = Lock()
        self.release_lock = Lock()
        self.last_checked = 0
        self.release = None
        self.checked = False
        self.runtime_enabled = True
        self.record = self.load_record()
        # A previous process may have been stopped by the normal rebuild. Keep
        # its reviewed target and only mark success once this build is healthy.
        if self.record["stage"] in BUSY:
            if self.revision == self.record.get("target_revision"):
                self.record["stage"] = "checking"
            else:
                self.record.update(stage="interrupted", finished_at=utcnow().isoformat())
            self.save_record()
        elif self.record["stage"] in {"failed", "interrupted"} and self.revision == self.record.get("target_revision"):
            self.record["stage"] = "checking"
            self.save_record()

    def load_record(self):
        try:
            with self.path.open("rb") as file:
                record = json.loads(file.read(4097))
            if record["stage"] in STAGES and valid(REVISION, record.get("target_revision")):
                return record
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return dict(IDLE)

    def save_record(self):
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w") as file:
            json.dump(self.record, file)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(self.path)
        directory = os.open(self.path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def supervisor_route(self, info):
        """Refuse rebuild when HA requires updating X Platform itself first."""
        if not self.token or not self.revision or not self.created:
            return False
        version, newest = info.get("version"), info.get("version_latest")
        return (isinstance(version, str) and bool(version) and version == newest
                and info.get("build") is True and info.get("detached") is False
                and info.get("update_available") is False and info.get("available") is True)

    def check(self, force=False):
        with self.release_lock:
            age = monotonic() - self.last_checked
            if not force or (self.last_checked and age < 5):
                return self.release
            try:
                self.release = self.fetch()
                self.checked = True
            except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
                self.release = None
                self.checked = False
            finally:
                self.last_checked = monotonic()
            return self.release

    def newer(self, candidate):
        try:
            return (bool(candidate and self.revision and self.created)
                    and self.revision != candidate["target_revision"]
                    and timestamp(candidate["created"]) > timestamp(self.created))
        except (ValueError, KeyError, TypeError):
            return False

    def on_ready(self, still_running=lambda: True):
        with self.lock:
            if (not self.runtime_enabled or not still_running() or self.record["stage"] != "checking"
                    or self.revision != self.record.get("target_revision")):
                return
            self.record.update(stage="healthy", finished_at=utcnow().isoformat())
            self.save_record()

    def public_state(self):
        info = self.status_info()
        with self.lock:
            return {**self.record, "mode": MODE, "eligible": self.runtime_enabled and self.supervisor_route(info),
                    "stage": "checking" if self.record["stage"] == "requested" else self.record["stage"]}

    def request(self, current, target, digest, backup_confirmed):
        if (backup_confirmed is not True or not valid(REVISION, current)
                or current != self.revision or not valid(REVISION, target)
                or target == current or not valid(DIGEST, digest) or not self.token):
            raise ValueError("Review the release and confirm that a manual backup exists")
        with self.lock:
            if not self.runtime_enabled:
                raise ValueError("Workspace Core is removed.")
            if self.record["stage"] in BUSY:
                raise ValueError("Workspace Core already has a pending update")
            self.record = {"stage": "requested", "started_at": utcnow().isoformat(),
                           "target_revision": target, "previous_revision": current}
            self.save_record()
        Thread(target=self.update_worker, args=(target, digest), daemon=True).start()
        return {**self.record, "stage": "checking", "mode": MODE, "eligible": True}

    def complete_failure(self, stage):
        with self.lock:
            self.record.update(stage=stage, finished_at=utcnow().isoformat())
            self.save_record()

    def update_worker(self, target, digest):
        # Validate a fresh official candidate independently of HTML/form/Core
        # input, then let Supervisor own the rebuild and restart. Supervisor
        # builds latest with --pull, so final identity is verified after boot.
        try:
            candidate = self.fetch()
            if (not self.newer(candidate) or candidate["target_revision"] != target
                    or candidate["digest"] != digest or not self.supervisor_route(self.app_info())):
                self.complete_failure("blocked")
                return
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
            self.complete_failure("blocked")
            return
        with self.lock:
            self.record["stage"] = "installing"
            self.save_record()
        try:
            self.delay(1)  # Return the acknowledgement before Supervisor stops this app.
            self.rebuild(self.token)
        except (OSError, HTTPException, ValueError, TypeError, AttributeError):
            self.complete_failure("interrupted")
            return
        # Normally Supervisor stops this process. A reply without a restart
        # does not prove a successful installation and must not show "healthy".
        self.complete_failure("interrupted")


def socket_server(core_root, process, updates, core_uid, core_gid):
    """Accept only the known Core server process, not same-UID package workers."""
    path = core_root / SOCKET.removeprefix("/")
    path.parent.mkdir(mode=0o755, exist_ok=True)
    if path.parent.is_symlink() or path.parent.stat().st_uid != 0:
        raise ValueError("Updater socket directory is not root-owned")
    path.unlink(missing_ok=True)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(3)
            try:
                pid, uid, _ = struct.unpack("3i", self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != core_uid or pid != process.pid or process.poll() is not None:
                    return
                raw = self.rfile.readline(4097)
                if len(raw) > 4096 or not raw.endswith(b"\n"):
                    return
                params = json.loads(raw)
                if params == {"action": "status"}:
                    state = updates.public_state()
                elif (isinstance(params, dict) and params.get("action") == "update"
                      and set(params) == {"action", "current_revision", "target_revision", "digest", "backup_confirmed"}):
                    state = updates.request(params["current_revision"], params["target_revision"],
                                            params["digest"], params["backup_confirmed"])
                else:
                    raise ValueError("Invalid updater request")
                self.wfile.write(json.dumps({"ok": True, "state": state}).encode() + b"\n")
            except (OSError, ValueError, TypeError):
                try:
                    self.wfile.write(b'{"ok":false}\n')
                except OSError:
                    pass

    # Create privately, then allow the Workspace process to connect. Kernel
    # credentials and the PID check enforce the actual process boundary.
    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True

    server = Server(str(path), Handler)
    os.chown(path, 0, core_gid)
    path.chmod(0o660)
    return server
