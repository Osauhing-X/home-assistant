# Getting started

Install and start **X Platform**. Core starts inside the app, using the official public image. **Open Workspace Core** in the launcher uses the app’s actual mapped port (3012 by default) and a private LAN IPv4 address. The address is detected automatically. If the link doesn't appear, open Home Assistant in your browser using the server’s local IPv4 address instead of its hostname, then reopen X Platform and check that the Core port is mapped in the app’s network settings. A custom local name such as `ha.home` is not a valid HTTP sign-in address for Core; use its LAN IP. Workspace has its own sign-in. The Home Assistant sidebar opens the X Platform launcher, not the Workspace sign-in itself.

The launcher installs X Entities under `custom_components/extaas_com` without editing `configuration.yaml`, creating an integration entry or restarting Home Assistant. Restart Home Assistant after the initial copy. In **Settings → Devices & services**, accept the discovered **X Platform**, or add **X Entities** manually. The Supervisor offers discovery with the app hostname and internal port 3000. No entity data or credentials are sent by discovery. Before a user confirms, no integration entry is created. Existing compatible device discovery via Zeroconf remains available.

## Updates

X Platform checks the public X Entities source once every 24 hours while it is running. It stages a newer version next to the installed one without changing the running integration. Open X Platform, review Installed and Available, and choose **Install X Entities update**. Then restart Home Assistant when convenient. The previous component files are backed up in `/data/x-entities-backups`. There is no automatic install or restart. Offline checks leave the current version and any staged update intact.

Core updates are packaged with X Platform. The app starts Core as a separate non-root process in the same container, within its own filesystem root and without Supervisor credentials. Its `/data` is this add-on’s dedicated configuration storage, not the Home Assistant configuration folder. The launcher reports Core startup failures separately. No Docker socket is mounted. Do not expose the Workspace port directly to the internet.

## If you already installed the separate Workspace Core app

This repository no longer offers the separate app to new installations. Your existing app and its data are **not** removed or moved by X Platform. Back up or export your existing Workspace before moving it. X Platform starts with fresh Core storage; do not assume the old configuration will appear automatically. Avoid two active instances against the same business data. Stop the old instance when you are ready to switch; keep its backup until the new instance has been verified.

## Workspace-to-HA Data bridge

HA discovery here is for configuring X Entities and monitoring the embedded Core. The reverse Data bridge still requires the separate Workspace Connect flow and is not enabled.
