# Changelog

## 1.1.0

- Move this package without changing its Supervisor slug or data directory.
- Use the public Workspace Core image and point Open Web UI at /login.


## 1.0.0 — 2026-10-29

- Replace the separate X Platform manager with the shared Workspace Core add-on.
- Preserve Core data under Supervisor /data and expose its authenticated web UI on a configurable mapped port.
- Do not grant Docker, Supervisor control, host-network or HA configuration access.
- Support amd64/aarch64 only; ingress and automatic legacy registry conversion are not claimed.
