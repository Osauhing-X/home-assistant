"""Pure validation for the read-only Workspace connectivity check."""
import ipaddress
import json
import re

def workspace_health_url(host, port):
    if not isinstance(host, str) or not host or len(host) > 253:
        raise ValueError("Invalid Workspace host")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("Invalid Workspace port")
    try:
        address = ipaddress.ip_address(host)
        target = f"[{address}]" if address.version == 6 else str(address)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,251}[A-Za-z0-9])?", host):
            raise ValueError("Invalid Workspace host") from None
        target = host.lower()
    return f"http://{target}:{port}/health"

def is_workspace_health(value):
    return isinstance(value, dict) and value.get("ok") is True and value.get("service") == "workspace-core"

async def async_workspace_health(session, host, port, *, timeout=10):
    """Check the same bounded, non-redirecting health contract during setup and polling."""
    url = workspace_health_url(host, port)
    async with session.get(url, timeout=timeout, allow_redirects=False) as response:
        if response.status != 200:
            return False
        # StreamReader.read(n) may return less than n before EOF. Read all
        # chunks up to one byte beyond the limit; never buffer an unbounded body.
        body = bytearray()
        while len(body) <= 4096:
            chunk = await response.content.read(4097 - len(body))
            if not chunk:
                break
            body.extend(chunk)
        if len(body) > 4096:
            return False
        try:
            return is_workspace_health(json.loads(body))
        except (ValueError, UnicodeError):
            return False
