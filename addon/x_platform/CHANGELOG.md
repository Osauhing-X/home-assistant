# Changelog

## 3.1.5

- Add an explicit, confirmed Workspace Core removal and reinstall action. Removal verifies that all managed Core process groups have stopped, survives app restart/rebuild and retains Workspace data and X Entities. An unverified cleanup remains pending and blocks reinstall.
- Include X Entities 3.1.2 with bounded Workspace JSON health checks and recovery on the next status poll.

## 3.1.4

- Separate the Workspace introduction and website link from version information and update controls.
- Give X Entities the same clearer layout. Update behavior is unchanged.

## 3.1.3

- Show the installed and available Workspace builds and their status. An explicit, confirmed update asks Home Assistant to rebuild the app.
- Preserve supported legacy X Entities staged files and remove the retired native X Entities install action.

- Check for newer X Entities versions once per day; stage without applying.
- An explicit launcher action installs the reviewed version with a backup. Restart Home Assistant manually.

## 3.1.2

- Remove the manual Workspace LAN IP setting; the launcher detects the address automatically.

## 3.1.1

- Open Workspace Core directly at a private LAN IP and the actual mapped port.
- Add an optional private LAN IP override and clarify when no direct link is available.

## 3.1.0

- Run upstream Workspace Core inside X Platform with isolated storage and no Supervisor credential.
- Offer native X Entities setup over Supervisor discovery while retaining legacy Zeroconf.
- Stop listing a separate Workspace Core app. Existing installs and saved data are not removed.

## 3.0.0

- Reintroduce X Platform as a Home Assistant adapter, not an application runtime.
- Install bundled X Entities on first start without overwriting existing files.
- Offer Workspace Core as a separate Supervisor-managed app.
- Stage newer X Entities releases and support applying them after backing up the installed version.
