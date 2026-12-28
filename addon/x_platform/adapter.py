"""Install the bundled native HA component, then serve an ingress-only launcher."""

import fcntl
import hashlib
from ipaddress import IPv4Address, IPv4Network
import socket
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from datetime import datetime, timezone
from pathlib import Path
import shutil
import tempfile
from urllib.parse import parse_qs, urlsplit
from secrets import compare_digest, token_urlsafe

DOMAIN = "extaas_com"
REPOSITORY = "https://github.com/Osauhing-X/home-assistant"
REPOSITORY_ID = hashlib.sha1(REPOSITORY.lower().encode(), usedforsecurity=False).hexdigest()[:8]

SETTINGS_URL = f"/config/app/{REPOSITORY_ID}_x_platform/config"
STATES = {
    "installed": "Restart Home Assistant",
    "staged": "Update ready",
    "updated": "Restart Home Assistant",
    "present": "Up to date",
    "disabled": "Install disabled",
    "conflict": "Needs review",
    "error": "Check app log",
}
INGRESS_GATEWAY = "172.30.32.2"
MESSAGES = {
    "installed": "X Entities files installed. Restart Home Assistant, then add X Entities under Devices & services if it is not already configured.",
    "staged": "A newer X Entities version is ready. Install it when you are ready, then restart Home Assistant.",
    "updated": "X Entities was updated and the previous version was backed up. Restart Home Assistant to load the new version.",
    "present": "X Entities files already exist. Existing files were not changed.",
    "disabled": "Automatic installation is disabled. Existing X Entities files were not changed.",
    "conflict": "The X Entities destination is not a normal component directory. Review it before installing; nothing was overwritten.",
    "error": "X Entities could not be installed. See the X Platform app log.",
}


def read_options(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return {}


def component_version(directory):
    manifest = directory / "manifest.json"
    if not directory.is_dir() or directory.is_symlink() or not manifest.is_file() or manifest.is_symlink():
        raise ValueError("Not a valid X Entities component directory.")
    data = json.loads(manifest.read_text())
    version = data.get("version") if isinstance(data, dict) and data.get("domain") == DOMAIN else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("X Entities version or domain is invalid.")
    return tuple(map(int, version.split(".")))


def copy_component(source, target):
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc", "new_version", ".x-platform-stage"
    ))


def install_component(source, ha_config, enabled=True, lock_path=None, *, apply_updates=False, backup_dir=None, allow_initial_install=True, expected_version=None):
    """Populate an absent destination, or stage/apply only a newer bundled version."""
    if not enabled:
        return "disabled"
    if not ha_config.is_dir() or ha_config.is_symlink():
        raise ValueError("Home Assistant configuration mount is unavailable.")
    components = ha_config / "custom_components"
    components.mkdir(exist_ok=True)
    if components.is_symlink() or not components.is_dir():
        raise ValueError("The custom_components path is not a normal directory.")
    destination = components / DOMAIN
    with (lock_path or ha_config / ".x-platform-entities.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if expected_version is not None and not (source / ".x-platform-stage").is_file():
            raise ValueError("The selected X Entities update is no longer staged.")
        available = component_version(source)
        if expected_version is not None and ".".join(map(str, available)) != expected_version:
            raise ValueError("The staged version changed. Reload and review it again.")
        if not (source / "__init__.py").is_file():
            raise ValueError("The X Entities component has no entry point.")
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
            return "conflict"
        if not destination.exists():
            if not allow_initial_install:
                return "conflict"
            with tempfile.TemporaryDirectory(prefix=".x-platform-", dir=components) as tmp:
                staged = Path(tmp) / DOMAIN
                copy_component(source, staged)
                if destination.exists() or destination.is_symlink():
                    return "conflict"
                staged.rename(destination)
            return "installed"
        try:
            current = component_version(destination)
        except (OSError, ValueError):
            return "conflict"
        if available <= current:
            return "present"
        if apply_updates:
            if backup_dir is None:
                raise ValueError("An X Entities update requires a backup directory.")
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            archive = backup_dir / (".".join(map(str, current)) + "-" + stamp)
            copy_component(destination, archive)
            with tempfile.TemporaryDirectory(prefix=".x-platform-update-", dir=components) as tmp:
                staged = Path(tmp) / DOMAIN
                previous = Path(tmp) / "previous"
                copy_component(source, staged)
                destination.rename(previous)
                try:
                    staged.rename(destination)
                except OSError:
                    previous.rename(destination)
                    raise
            return "updated"
        next_version = destination / "new_version"
        if next_version.is_symlink() or (next_version.exists() and not next_version.is_dir()):
            return "conflict"
        legacy_candidate = False
        if next_version.is_dir():
            try:
                staged_version = component_version(next_version)
                marker = next_version / ".x-platform-stage"
                trusted_stage = marker.is_file() and not marker.is_symlink()
                if trusted_stage and staged_version >= available:
                    return "staged"
                if not trusted_stage:
                    # An older installer could leave an unmarked 3.1.0 next
                    # to 3.0.x. Preserve that directory, but never trust it as
                    # the source of the new update. Unknown stages need review.
                    legacy_candidate = (
                        not marker.exists() and not marker.is_symlink()
                        and current[:2] == (3, 0)
                        and staged_version == (3, 1, 0)
                        and available >= (3, 1, 1)
                    )
                    if not legacy_candidate:
                        return "conflict"
            except (OSError, ValueError):
                return "conflict"
        with tempfile.TemporaryDirectory(prefix=".x-platform-stage-", dir=destination) as tmp:
            staged = Path(tmp) / DOMAIN
            previous = Path(tmp) / "previous"
            archive = None
            copy_component(source, staged)
            (staged / ".x-platform-stage").touch()
            if legacy_candidate:
                # The archive is on the same filesystem as the component. A
                # rename preserves even untrusted contents without traversing
                # or reading them. Only the new bundled copy becomes installable.
                archives = components / ".x-platform-legacy-stages"
                archives.mkdir(mode=0o700, exist_ok=True)
                if archives.is_symlink() or not archives.is_dir():
                    return "conflict"
                archive = Path(tempfile.mkdtemp(prefix="3.1.0-", dir=archives))
                previous = archive / DOMAIN
            try:
                if next_version.is_dir():
                    next_version.rename(previous)
                staged.rename(next_version)
            except OSError:
                if previous.exists():
                    previous.rename(next_version)
                if archive is not None:
                    archive.rmdir()
                raise
        return "staged"


def version_label(directory):
    try:
        return ".".join(map(str, component_version(directory)))
    except (OSError, ValueError):
        return "—"


def version_labels(source, config):
    parent = config / "custom_components"
    installed = "—" if config.is_symlink() or parent.is_symlink() else version_label(parent / DOMAIN)
    return installed, version_label(source)


LAN_NETWORKS = tuple(IPv4Network(cidr) for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
LOCAL_NAME = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,250}[a-z0-9])?\.(?:home(?:\.arpa)?|lan|local)", re.IGNORECASE)


def private_ipv4(value):
    try:
        addr = IPv4Address(value)
    except ValueError:
        return None
    return str(addr) if any(addr in network for network in LAN_NETWORKS) else None


def workspace_link(headers, port):
    """Build only a private-IP URL from the ingress peer's local host."""
    if type(port) is not int or not 1 <= port <= 65535:
        return ""
    candidates = [headers.get("Referer", ""), "//" + headers.get("Host", "")]
    for value in candidates:
        try:
            url = urlsplit(value)
        except ValueError:
            continue
        if url.scheme not in {"", "http", "https"} or url.username or url.password or not url.hostname:
            continue
        # Do not resolve public or arbitrary browser-supplied names.
        host = url.hostname.rstrip(".")
        address = private_ipv4(host)
        if not address and LOCAL_NAME.fullmatch(host):
            try:
                records = socket.getaddrinfo(host, None, socket.AF_INET, socket.SOCK_STREAM)
                addresses = {address for row in records if (address := private_ipv4(row[4][0]))}
                address = next(iter(addresses)) if len(addresses) == 1 else None
            except OSError:
                continue
        if address:
            return f"http://{address}:{port}/login"
    return ""


def html_page(status, installed="—", available="—", core_status="Starting Workspace Core…", core_url="", update_token="", notice="", *, core_details=None, core_update_token="", core_lifecycle_token=""):
    app = Path(__file__).parent
    template = app / "launcher.html"
    if not template.is_file():
        template = app / "web/dist/launcher.html"
    details = core_details or {}
    candidate = details.get("candidate") if core_update_token else None
    action = details.get("action") if core_lifecycle_token else None
    values = {
        "STATUS": MESSAGES[status],
        "STATE": STATES[status],
        "INSTALLED": installed,
        "AVAILABLE": available,
        "CORE_STATUS": core_status,
        "CORE_URL": core_url,
        "CORE_LINK_DISPLAY": "inline-flex" if core_url else "none",
        "CORE_HINT_DISPLAY": "block" if not core_url and details.get("status") == "Running" else "none",
        "SETTINGS_URL": SETTINGS_URL,
        "UPDATE_TOKEN": update_token,
        "UPDATE_DISPLAY": "inline-flex" if update_token else "none",
        "UPDATE_NOTICE": notice,
        "CORE_INSTALLED": details.get("installed", "Not recorded"),
        "CORE_AVAILABLE": details.get("available", "Not verified"),
        "CORE_PHASE": details.get("status", "Starting"),
        "CORE_NOTICE": details.get("hint", ""),
        "CORE_UPDATE_DISPLAY": "inline-block" if candidate else "none",
        "CORE_UPDATE_TOKEN": core_update_token if candidate else "",
        "CORE_CURRENT_REVISION": details.get("current", "") if candidate else "",
        "CORE_TARGET_REVISION": candidate["target_revision"] if candidate else "",
        "CORE_RELEASE_DIGEST": candidate["digest"] if candidate else "",
        "CORE_LIFECYCLE_TOKEN": core_lifecycle_token if action in {"remove", "install"} else "",
        "CORE_REMOVE_DISPLAY": "inline-block" if action == "remove" else "none",
        "CORE_INSTALL_DISPLAY": "inline-flex" if action == "install" else "none",
        "CORE_CHECK_DISPLAY": "none" if action == "install" or details.get("status") == "Removal pending" else "inline-flex",
    }
    return re.sub(
        r"__X_PLATFORM_([A-Z_]+)__",
        lambda match: escape(values[match[1]]),
        template.read_text(),
    ).encode()


def handler_for(status, installed="—", available="—", core_status=lambda: "Starting Workspace Core…",
                core_link=lambda headers: "", *, versions=None, apply=None, core_summary=None, core_apply=None, core_lifecycle=None):
    token = token_urlsafe(32)
    core_token = token_urlsafe(32)
    lifecycle_token = token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.client_address[0] != INGRESS_GATEWAY or (apply is None and core_apply is None and core_lifecycle is None):
                self.send_error(403)
                return
            if urlsplit(self.path).path not in ("/", ""):
                self.send_error(404)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= 2048 or self.headers.get_content_type() != "application/x-www-form-urlencoded":
                    self.send_error(400)
                    return
                self.connection.settimeout(3)
                params = parse_qs(self.rfile.read(length).decode("ascii"), max_num_fields=6, strict_parsing=True)
                if any(len(values) != 1 for values in params.values()):
                    self.send_error(400)
                    return
                if "workspace_action" in params:
                    if params["workspace_action"] == ["update"]:
                        self.apply_workspace_update(params)
                    else:
                        self.apply_workspace_lifecycle(params)
                    return
                given, version = params["token"][0], params["version"][0]
                if (apply is None or set(params) != {"token", "version"} or
                        not compare_digest(given, token) or not re.fullmatch(r"[0-9]{1,12}\.[0-9]{1,12}\.[0-9]{1,12}", version)):
                    self.send_error(403)
                    return
            except (OSError, ValueError, KeyError, TypeError):
                self.send_error(400)
                return
            try:
                result = apply(version)
                if result != "updated":
                    raise ValueError("The update could not be applied.")
                self.send_launcher("Restart Home Assistant to load the new version.", status_override="updated")
            except (OSError, ValueError):
                self.send_launcher("Update not applied. Reload to review the available version; check the X Platform log if it still fails.", code=409)

        def apply_workspace_lifecycle(self, params):
            required = {"workspace_action", "token", "confirmation"}
            if (core_lifecycle is None or set(params) != required
                    or params["workspace_action"][0] not in {"remove", "install"}
                    or not compare_digest(params["token"][0], lifecycle_token)):
                self.send_error(403)
                return
            action = params["workspace_action"][0]
            if params["confirmation"] != ["yes"]:
                self.send_launcher(code=409, core_notice="Confirm the Workspace action before continuing.")
                return
            try:
                core_lifecycle(action)
            except (OSError, ValueError):
                self.send_launcher(code=409, core_notice="Workspace action could not be completed. Review the current status and X Platform log.")
                return
            self.send_launcher(code=202, core_notice=(
                "Workspace Core removed. Saved Workspace data was retained." if action == "remove"
                else "Workspace Core is starting with the existing data."))

        def apply_workspace_update(self, params):
            required = {"workspace_action", "token", "current", "target", "digest", "backup"}
            if (core_apply is None or set(params) != required or params["workspace_action"] != ["update"]
                    or not compare_digest(params["token"][0], core_token)):
                self.send_error(403)
                return
            try:
                core_apply(params["current"][0], params["target"][0], params["digest"][0], params["backup"] == ["yes"])
            except (OSError, ValueError):
                self.send_launcher(code=409, core_notice="Update not started. Check the release and confirm that you have a backup.")
                return
            self.send_launcher(code=202, core_notice="Update requested. X Platform may go offline during the rebuild.")

        def do_GET(self):
            if self.client_address[0] != INGRESS_GATEWAY:
                self.send_error(403)
                return
            if urlsplit(self.path).path not in ("/", ""):
                self.send_error(404)
                return
            self.send_launcher(check_core=urlsplit(self.path).query == "workspace_check=1")

        def send_launcher(self, notice="", code=200, status_override=None, *, check_core=False, core_notice=""):
            phase, current, next_version = versions() if versions else (status, installed, available)
            if status_override:
                phase = status_override
            details = core_summary(check_core) if core_summary else {}
            if core_notice:
                details = {**details, "hint": core_notice}
            page = html_page(phase, current, next_version, core_status(), core_link(self.headers),
                             token if phase == "staged" and apply is not None else "", notice,
                             core_details=details, core_update_token=core_token if core_apply else "",
                             core_lifecycle_token=lifecycle_token if core_lifecycle else "")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(page)
    return Handler


def prepare_components():
    try:
        options = read_options(Path("/data/options.json"))
        status = install_component(
            Path(__file__).with_name(DOMAIN), Path("/homeassistant"),
            options.get("install_x_entities", True) is True, Path("/data/x-entities-install.lock"),
        )
    except (OSError, ValueError, AttributeError) as error:
        print(f"X Entities installation failed: {error}")
        status = "error"
    print(MESSAGES[status])
    versions = version_labels(Path(__file__).with_name(DOMAIN), Path("/homeassistant"))
    return (status, *versions)
