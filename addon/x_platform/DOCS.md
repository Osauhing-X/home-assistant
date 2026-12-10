# Getting started

Install and start **X Platform**. Core starts inside the app, using the official public image. **Open Web UI** on the X Platform app page opens Core on its mapped host port, 3012 by default. You can change that port in app network settings. Workspace has its own sign-in. The Home Assistant sidebar opens the X Platform launcher, not the Workspace sign-in itself.

The launcher installs X Entities under `custom_components/extaas_com` without editing `configuration.yaml`, creating an integration entry or restarting Home Assistant. Restart Home Assistant after the initial copy. In **Settings → Devices & services**, accept the discovered **X Platform**, or add **X Entities** manually. The Supervisor offers discovery with the app hostname and internal port 3000. No entity data or credentials are sent by discovery. Before a user confirms, no integration entry is created. Existing compatible device discovery via Zeroconf remains available.

## Updates

A newer bundled X Entities version is staged, not applied automatically by default. To apply it, enable **Apply X Entities updates** in app options and restart X Platform, then restart Home Assistant. The previous component files are backed up in `/data/x-entities-backups`. Do not edit the staged folder. The integration does not downgrade or overwrite an equal-version installation.

Core updates are packaged with X Platform. The app starts Core as a separate non-root process in the same container, with an explicit filesystem allowlist and without Supervisor credentials. Its durable data is at `/data/workspace`; the host needs Landlock ABI 3 or newer for Core to start. If unavailable, the launcher remains usable and reports the startup problem. No Docker socket is mounted. The filesystem policy denies Core access to the Home Assistant configuration mount. Do not expose the Workspace port directly to the internet.

## If you already installed the separate Workspace Core app

This repository no longer offers the separate app to new installations. Your existing app and its data are **not** removed or moved by X Platform. Back up or export your existing Workspace before moving it. X Platform starts with fresh Core storage; do not assume the old configuration will appear automatically. Avoid two active instances against the same business data. Stop the old instance when you are ready to switch; keep its backup until the new instance has been verified.

## Workspace-to-HA Data bridge

HA discovery here is for configuring X Entities and monitoring the embedded Core. The reverse Data bridge still requires the separate Workspace Connect flow and is not enabled.
