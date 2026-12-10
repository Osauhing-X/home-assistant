"""Read the published X Entities component from one immutable public commit."""
import base64
import hashlib
import json
from pathlib import Path
import re
import tempfile
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from adapter import component_version, install_component, read_options

API = "https://api.github.com/repos/Osauhing-X/home-assistant"
COMPONENT = "integrations/x_entities/custom_components/extaas_com"
DAY = 86400
MAX_FILE = 256 * 1024
MAX_TOTAL = 2 * 1024 * 1024
MAX_ENTRIES = 80
SAFE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
SAFE_SHA = re.compile(r"[a-f0-9]{40}")
ALLOWED_SUFFIXES = {".py", ".json", ".png", ".svg", ".webp", ".txt"}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = build_opener(_NoRedirect())


def get_json(path):
    request = Request(API + path, headers={"Accept": "application/vnd.github+json"})
    with HTTP.open(request, timeout=5) as response:
        payload = response.read(512 * 1024 + 1)
    if len(payload) > 512 * 1024:
        raise ValueError("X Entities source response is too large.")
    return json.loads(payload)


def fetch_update(current, work, fetch=get_json):
    ref = fetch("/git/ref/heads/main")["object"]["sha"]
    if not isinstance(ref, str) or not SAFE_SHA.fullmatch(ref):
        raise ValueError("Invalid source revision.")

    def contents(path):
        return fetch("/contents/" + quote(path, safe="/") + "?ref=" + ref)

    def decode(blob):
        if blob["type"] != "file" or blob["encoding"] != "base64":
            raise ValueError("Expected a regular X Entities file.")
        raw = base64.b64decode(blob["content"].replace("\n", ""), validate=True)
        if len(raw) != blob["size"] or len(raw) > MAX_FILE:
            raise ValueError("Invalid X Entities file size.")
        header = f"blob {len(raw)}\0".encode()
        digest = hashlib.sha1(header + raw, usedforsecurity=False).hexdigest()
        if digest != blob["sha"]:
            raise ValueError("X Entities file hash mismatch.")
        return raw

    src = work / "extaas_com"
    src.mkdir()
    manifest_path = COMPONENT + "/manifest.json"
    manifest_blob = contents(manifest_path)
    manifest_raw = decode(manifest_blob)
    (src / "manifest.json").write_bytes(manifest_raw)
    if component_version(src) <= current:
        return None

    total = len(manifest_raw)
    seen = 0

    def copy_dir(rel, depth=0):
        nonlocal total, seen
        if depth > 4:
            raise ValueError("X Entities source has too many nested folders.")
        entries = contents(COMPONENT + rel)
        if not isinstance(entries, list):
            raise ValueError("Expected an X Entities source directory.")
        names = set()
        for item in entries:
            seen += 1
            name = item["name"]
            if seen > MAX_ENTRIES or not SAFE_NAME.fullmatch(name) or name in names:
                raise ValueError("Invalid X Entities source entry.")
            names.add(name)
            if name in {"new_version", "__pycache__"}:
                raise ValueError("Unexpected generated component directory.")
            path = rel + "/" + name
            target = src / path.lstrip("/")
            if item["type"] == "dir":
                target.mkdir()
                copy_dir(path, depth + 1)
            elif item["type"] == "file" and target.suffix in ALLOWED_SUFFIXES:
                blob = manifest_blob if path == "/manifest.json" else contents(COMPONENT + path)
                if blob["sha"] != item["sha"]:
                    raise ValueError("X Entities file differs from its pinned directory entry.")
                raw = decode(blob)
                if path == "/manifest.json":
                    continue
                total += len(raw)
                if total > MAX_TOTAL:
                    raise ValueError("X Entities source exceeds its size limit.")
                target.write_bytes(raw)
            else:
                raise ValueError("X Entities release contains an unsupported file type.")

    copy_dir("")
    if not (src / "__init__.py").is_file():
        raise ValueError("X Entities entry point is missing.")
    return src


def check_if_due(now, stamp, config, options_file, lock, fetch=get_json):
    """Record the attempt before networking so restarts cannot trigger repeat requests."""
    if read_options(options_file).get("install_x_entities", True) is not True:
        return None
    components = config / "custom_components"
    if config.is_symlink() or components.is_symlink():
        return None
    installed = components / "extaas_com"
    try:
        version = component_version(installed)
    except (OSError, ValueError):
        return None
    staged = installed / "new_version"
    if (staged / ".x-platform-stage").is_file():
        try:
            version = max(version, component_version(staged))
        except (OSError, ValueError):
            return None
    try:
        prior = int(stamp.read_text())
    except (OSError, ValueError):
        prior = None
    if prior is not None and 0 <= now - prior < DAY:
        return None
    temp_stamp = stamp.with_suffix(".tmp")
    temp_stamp.write_text(str(int(now)))
    temp_stamp.replace(stamp)
    with tempfile.TemporaryDirectory(prefix="x-entities-", dir=stamp.parent) as tmp:
        source = fetch_update(version, Path(tmp), fetch)
        if source is not None:
            return install_component(source, config, lock_path=lock, allow_initial_install=False)
    return None
