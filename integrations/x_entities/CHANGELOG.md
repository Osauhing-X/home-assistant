# Changelog

## 3.1.2

- Fix Workspace connectivity polling to use the verified JSON /health response rather than the legacy OK heartbeat. The sensor refreshes on failure and recovery, without redirects or unbounded response reads.
- Match manual Workspace setup's default port to X Platform (3012).

## 3.0.0 — 2026-10-29

- Separate the Workspace package manifest from the native HA component manifest; require the home-assistant host platform.
- Add verified, bounded read-only Workspace Core connectivity setup and sensor.
- Preserve the native extaas_com domain and legacy entry protocol; do not advertise retired X manager controls for Core connections.
- Require HA API authentication for dynamic entity publishing and stop logging request payloads.
