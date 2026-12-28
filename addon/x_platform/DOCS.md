# Getting started

Install and start **X Platform**. Core starts inside the app, using the official public image. **Open Workspace Core** in the launcher uses the app’s actual mapped port (3012 by default) and a private LAN IPv4 address. The address is detected automatically. If the link doesn't appear, open Home Assistant in your browser using the server’s local IPv4 address instead of its hostname, then reopen X Platform and check that the Core port is mapped in the app’s network settings. A custom local name such as `ha.home` is not a valid HTTP sign-in address for Core; use its LAN IP. Workspace has its own sign-in. The Home Assistant sidebar opens the X Platform launcher, not the Workspace sign-in itself.

The launcher installs X Entities under `custom_components/extaas_com` without editing `configuration.yaml`, creating an integration entry or restarting Home Assistant. Restart Home Assistant after the initial copy. In **Settings → Devices & services**, accept the discovered **X Platform**, or add **X Entities** manually. The Supervisor offers discovery with the app hostname and internal port 3000. No entity data or credentials are sent by discovery. Before a user confirms, no integration entry is created. Existing compatible device discovery via Zeroconf remains available.

## Remove or reinstall Workspace Core

To remove the embedded Workspace instance while retaining X Platform and X Entities, open **Remove** on the Workspace Core card and confirm. Save work and finish active jobs before stopping Core. The launcher stops the Core process, disables its updater and records the removal persistently in X Platform's private storage; restarts and rebuilds do not start a removed Core. The Core port is no longer served and X Entities reports Workspace offline on the next health poll.

The official image's bundled files remain part of X Platform, so this does not reclaim the image's disk space or erase Workspace data. Choose **Install Workspace Core** to start Core again from the bundled image and reuse the preserved data. The launcher will not remove or reinstall while a Core rebuild is pending. No Home Assistant entities, configuration, integration entries or saved Workspace data are deleted.

## Updates

X Platform checks the public X Entities source once every 24 hours while it is running. It stages a newer version next to the installed one without changing the running integration. Open X Platform, review Installed and Available, and choose **Install X Entities update**. Then restart Home Assistant when convenient. The previous component files are backed up in `/data/x-entities-backups`. There is no automatic install or restart. Offline checks leave the current version and any staged update intact.

Workspace Core runs as a non-root process in the same container, without Supervisor credentials. Its `/data` is this add-on’s dedicated configuration storage. No Docker socket is mounted. Do not expose the Workspace port directly to the internet.

In X Platform, choose **Check for updates**. The official registry identifies the installed and latest builds by their revision. If **Update** is available, first back up both your X Platform app and Workspace data, finish any active Workspace jobs, and save your work. Confirm that backup in the launcher before starting. Home Assistant Supervisor rebuilds the current source app with a fresh pull of the official Core image and restarts it. Workspace is unavailable while it rebuilds. The rebuild does not create a backup, restore an old image, or pin the registry tag during the build. After restart the launcher verifies that the reviewed build is running. If the rebuild fails, check the Home Assistant Supervisor log and use your backup to recover if necessary.

If X Platform itself has an update pending, install it first from Home Assistant's app page. An X Platform image that does not record its Core revision cannot verify a Core update. Core builds with the supported Home Assistant updater can also request the same operation from Workspace's Core updates interface as a local Workspace administrator. Only the Workspace Core server process can connect to the Unix updater socket. The launcher never grants itself Supervisor manager access.

## If you already installed the separate Workspace Core app

This repository no longer offers the separate app to new installations. Your existing app and its data are **not** removed or moved by X Platform. Back up or export your existing Workspace before moving it. X Platform starts with fresh Core storage; do not assume the old configuration will appear automatically. Avoid two active instances against the same business data. Stop the old instance when you are ready to switch; keep its backup until the new instance has been verified.
