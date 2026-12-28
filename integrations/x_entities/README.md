# Home Assistant Entities

This is a native Home Assistant integration, not a second Workspace manager. The root Workspace manifest declares platforms: ["home-assistant"]. Core must reject installation/activation on other hosts.

X Platform copies **custom_components/extaas_com** into Home Assistant's custom_components directory automatically. Restart Home Assistant to load it. The inner manifest.json is the native HA manifest; the package-root manifest.json belongs to Workspace. Do not copy the root manifest into the native component directory.

Confirm the discovered X Platform entry under Settings → Devices & services, or add **X Entities** manually and choose workspace-core. Enter your HA host/LAN address and Workspace's mapped port (default 3012). Setup checks the exact Workspace /health response without redirects. The integration creates a read-only connectivity sensor that checks the same JSON health contract every 30 seconds. A stopped, removed or unreachable Core is reported offline and automatically recovers when its health endpoint responds again. It does not expose Core administrator sessions, install packages or use the retired X update API. Legacy node entries retain their existing protocol; the stable HA domain extaas_com and stored entity IDs are retained.

If X Entities is already installed, X Platform stages newer releases without replacing the running component. Open **X Platform** and choose **Install X Entities update** when you are ready; then restart Home Assistant. The legacy Home Assistant update tile is informational for X Entities and does not call the retired update endpoint. Existing config entries and entity IDs are retained.

Dynamic entity publishing to /api/extaas_com now requires normal Home Assistant API authentication. Old anonymous publisher examples are retired. Application entity/action migration and live HA/Supervisor acceptance remain separate checks; this package does not claim complete old X bridge parity.
