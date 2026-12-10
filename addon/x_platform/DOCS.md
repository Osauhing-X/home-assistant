# Getting started

1. Install and start **X Platform**.
2. Open the X Platform web UI and check the X Entities status. On first installation, restart **Home Assistant** itself; restarting only X Platform is not enough.
3. If not previously configured, add **Workspace Entities** under Settings → Devices & services. The existing native domain remains `extaas_com`.
4. To install Workspace separately, choose **Open Workspace Core in Home Assistant**. If the link cannot open your instance, go to **Settings → Apps → App Store** and select **Workspace Core** under **Osaühing X**.
5. Start Workspace Core, then choose its own **Open Web UI** to complete setup or sign in.

`install_x_entities` defaults to true. Setting it to false does not remove any files. X Platform never automatically restarts Home Assistant. By default newer versions are only staged; see below for applying them.

The adapter needs write access to Home Assistant's configuration directory for the native integration. Its launcher is only exposed through authenticated Home Assistant ingress. It does not install Workspace in the background, share administrative credentials, or publish any services to the internet.

## X Entities updates

Each X Platform release includes a verified snapshot of the native integration from this repository. When X Platform starts it compares the bundled and installed versions. A newer bundled version is copied into `custom_components/extaas_com/new_version` without changing the running integration. Equal and older versions are not installed.

To confirm updates, enable **Apply X Entities updates** in X Platform configuration and restart X Platform. It backs up the old files in its own `/data/x-entities-backups` before applying the newer version. Restart Home Assistant itself afterwards. Leave the option on if you want future newer versions applied on X Platform startup, or turn it off to keep them staged. The retired manager's old update API is not used.

## UI resources and Data bridge

The launcher uses the shared `corporate_visual_identity.css` and `accessibility.css` from the Osaühing X public repository. Both are copied unchanged under `web/ui_resources/style` and embedded at build time, so the ingress page does not load external assets.

The launcher shows the installed and bundled X Entities versions. **Manage X Entities** opens this app's Home Assistant page; changes to the update option still require restarting X Platform, then restarting Home Assistant to load the updated integration.

The Data bridge section explains the planned Workspace Connect setup. It does not expose a Home Assistant API, discover services, pair devices or accept credentials in this release.
