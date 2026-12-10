# Osaühing X apps for Home Assistant

[Add the Osaühing X repository to Home Assistant](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FOsauhing-X%2Fhome-assistant)

1. Install and start [**X Platform**](addon/x_platform/). Workspace Core runs inside that app; there is no separate Core app to install. The app uses the official Core image and does not fork Core.
2. X Platform copies the bundled **X Entities** into Home Assistant's custom components. On first install or after applying an update, restart Home Assistant. Under **Settings → Devices & services**, confirm discovered **X Platform** or add **X Entities** manually.
3. On the X Platform app page, choose **Open Web UI** to finish Workspace setup, using a separate Workspace administrator sign-in. X Platform's sidebar panel shows the integration and Core status.

See [installation and migration notes](addon/x_platform/DOCS.md) before upgrading an existing deployment. The reverse Workspace-to-HA Data bridge is not part of this version.
