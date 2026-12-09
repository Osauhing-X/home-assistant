# Workspace Core installation

1. Install **Workspace Core** in Home Assistant, either from X Platform or directly from the Osaühing X app store listing.
2. Choose a free local port (default 3010) under the app's network settings and start it.
3. Choose **Open Web UI**. The launcher points to `http://<HA-host>:<mapped-port>/login`; when changing the published port, continue to use the port shown by Home Assistant. If you see a 404, check the exact host and mapped port, open `/health` on that same address, and compare the result with the app logs.
4. Complete Workspace's administrator setup or sign in. HA sign-in is separate.

This app builds from `ghcr.io/osauhing-x/workspace-core:latest`. Updating the Core tag upstream does not silently replace an already installed Home Assistant app; an app rebuild or version update is needed. No Core code is forked.

No Docker socket, host network, Supervisor API or HA API grant is used. Supervisor credentials are cleared before Core starts. Core data is in `/data` and is eligible for Supervisor backups. Back up the app before upgrading. Do not copy the legacy X Platform manager registry into this folder.

Workspace does not expose dedicated application ports automatically. Public exposure is not enabled by installing the app.
