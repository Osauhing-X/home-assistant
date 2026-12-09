# Osaühing X apps for Home Assistant

[Add the Osaühing X repository to Home Assistant](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FOsauhing-X%2Fhome-assistant)

1. Install and start [**X Platform**](addon/x_platform/). It adds the native [X Entities](integrations/x_entities/) files if missing. It never replaces an existing installation. After the first copy, restart Home Assistant and add **Workspace Entities** under **Settings → Devices & services** if it is not already configured.
2. Open **X Platform** in Home Assistant and choose **Open Workspace Core in Home Assistant** only if you want Workspace. Home Assistant installs and runs [**Workspace Core**](addon/workspace_core/) as a separate app. It uses the official Core image and its own persistent data and sign-in.

The apps support Home Assistant with Supervisor on amd64 and aarch64. The X Platform adapter offers the install in the app store; it does not need the Docker socket or a Supervisor control token. Workspace can also be installed directly from the store without X Platform.

Back up any legacy X Platform or Workspace app before upgrading. Existing app slugs and the native integration domain stay the same. The old manager's app registry is not a Workspace Core registry. Removing old source packages from this repository does not delete already installed containers or their saved data.
