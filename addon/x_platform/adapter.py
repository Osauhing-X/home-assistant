"""Install the bundled native HA component, then serve an ingress-only launcher."""

import fcntl
import hashlib
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
from datetime import datetime, timezone
from pathlib import Path
import shutil
import tempfile
from urllib.parse import urlencode, urlsplit

DOMAIN = "extaas_com"
REPOSITORY = "https://github.com/Osauhing-X/home-assistant"
REPOSITORY_ID = hashlib.sha1(REPOSITORY.lower().encode(), usedforsecurity=False).hexdigest()[:8]
def app_store_url(slug):
    return "https://my.home-assistant.io/redirect/supervisor_app/?" + urlencode({
        "app": f"{REPOSITORY_ID}_{slug}",
        "repository_url": REPOSITORY,
    })


WORKSPACE_URL = app_store_url("workspace_core")
SETTINGS_URL = app_store_url("x_platform")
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
    "installed": "X Entities files installed. Restart Home Assistant, then add Workspace Entities under Devices & services if it is not already configured.",
    "staged": "A newer X Entities version is ready. To apply it, enable Apply X Entities updates in the X Platform configuration and restart X Platform.",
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


def install_component(source, ha_config, enabled=True, lock_path=None, *, apply_updates=False, backup_dir=None):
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
    available = component_version(source)
    if not (source / "__init__.py").is_file():
        raise ValueError("The bundled X Entities component has no entry point.")
    with (lock_path or ha_config / ".x-platform-entities.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if destination.is_symlink() or (destination.exists() and not destination.is_dir()):
            return "conflict"
        if not destination.exists():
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
        if next_version.is_dir():
            try:
                if component_version(next_version) >= available:
                    return "staged"
                if not (next_version / ".x-platform-stage").is_file():
                    return "conflict"
            except (OSError, ValueError):
                return "conflict"
        with tempfile.TemporaryDirectory(prefix=".x-platform-stage-", dir=destination) as tmp:
            staged = Path(tmp) / DOMAIN
            previous = Path(tmp) / "previous"
            copy_component(source, staged)
            (staged / ".x-platform-stage").touch()
            if next_version.is_dir():
                next_version.rename(previous)
            try:
                staged.rename(next_version)
            except OSError:
                if previous.exists():
                    previous.rename(next_version)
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


def html_page(status, installed="—", available="—"):
    app = Path(__file__).parent
    template = app / "launcher.html"
    if not template.is_file():
        template = app / "web/dist/launcher.html"
    values = {
        "STATUS": MESSAGES[status],
        "STATE": STATES[status],
        "INSTALLED": installed,
        "AVAILABLE": available,
        "WORKSPACE_URL": WORKSPACE_URL,
        "SETTINGS_URL": SETTINGS_URL,
    }
    return re.sub(
        r"__X_PLATFORM_([A-Z_]+)__",
        lambda match: escape(values[match[1]]),
        template.read_text(),
    ).encode()


def handler_for(status, installed="—", available="—"):
    page = html_page(status, installed, available)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.client_address[0] != INGRESS_GATEWAY:
                self.send_error(403)
                return
            if urlsplit(self.path).path not in ("/", ""):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(page)
    return Handler


def main():
    try:
        options = read_options(Path("/data/options.json"))
        status = install_component(
            Path(__file__).with_name(DOMAIN), Path("/homeassistant"),
            options.get("install_x_entities", True) is True, Path("/data/x-entities-install.lock"),
            apply_updates=options.get("apply_x_entities_updates", False) is True,
            backup_dir=Path("/data/x-entities-backups"),
        )
    except (OSError, ValueError, AttributeError) as error:
        print(f"X Entities installation failed: {error}")
        status = "error"
    print(MESSAGES[status])
    versions = version_labels(Path(__file__).with_name(DOMAIN), Path("/homeassistant"))
    with ThreadingHTTPServer(("0.0.0.0", 8099), handler_for(status, *versions)) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
