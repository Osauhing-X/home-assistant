"""Runs inside the official HA image, with synthetic data and no network."""
import asyncio
import importlib
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from types import SimpleNamespace
sys.path.insert(0, "/config")
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.components.update import UpdateEntityFeature
from homeassistant.config_entries import ConfigEntries
from custom_components.extaas_com import api, config_flow, update, coordinator, binary_sensor
for name in ("coordinator", "sensor", "binary_sensor", "switch", "button", "update"):
    importlib.import_module("custom_components.extaas_com." + name)
assert api.ExtaasApiView.requires_auth is True
async def main():
    with tempfile.TemporaryDirectory(prefix="workspace-ha-acceptance-") as root:
        hass = HomeAssistant(root)
        hass.config_entries = ConfigEntries(hass, {})
        flow = config_flow.ExtaasConfigFlow()
        flow.hass = hass
        flow.handler = "extaas_com"
        flow.context = {"source": "user"}
        form = await flow.async_step_user()
        assert form["type"] == "form" and form["step_id"] == "user"
        bad = await flow.async_step_user({"service_name": "Synthetic Workspace", "host": "http://bad/path", "port": 3010, "protocol": "workspace-core"})
        assert bad["errors"]["base"] == "cannot_connect"
        class Body:
            def __init__(self, value):
                self.value = value
            async def read(self, maximum):
                raw, self.value = self.value[:maximum], self.value[maximum:]
                return raw
        class Response:
            def __init__(self, value=b'{"ok":true,"service":"workspace-core"}', status=200):
                self.status, self.content = status, Body(value)
            async def __aenter__(self): return self
            async def __aexit__(self, *_): return False
        class Session:
            def __init__(self, response=None):
                self.response = response
            def get(self, url, **kwargs):
                assert url == "http://127.0.0.1:3010/health"
                assert kwargs["allow_redirects"] is False
                if isinstance(self.response, Exception):
                    raise self.response
                return self.response or Response()
        with patch.object(config_flow, "async_get_clientsession", return_value=Session()):
            result = await flow.async_step_user({"service_name": "Synthetic Workspace", "host": "127.0.0.1", "port": 3010, "protocol": "workspace-core"})
        assert result["type"] == "create_entry"
        assert result["data"]["protocol"] == "workspace-core"
        discovered = config_flow.ExtaasConfigFlow()
        discovered.hass = hass
        discovered.handler = "extaas_com"
        discovered.context = {"source": "hassio"}
        with patch.object(config_flow, "async_get_clientsession", return_value=Session()):
            offer = await discovered.async_step_hassio(SimpleNamespace(config={"host": "127.0.0.1", "port": 3010}))
        assert offer["type"] == "form" and offer["step_id"] == "hassio_confirm"
        installed = await discovered.async_step_hassio_confirm({})
        assert installed["type"] == "create_entry"
        assert installed["data"]["protocol"] == "workspace-core"
        assert installed["data"]["port"] == 3010
        # Exercise the actual coordinator and connectivity entity across failure
        # and recovery. Setup and the 30-second poll must agree on JSON /health.
        workspace_entry = SimpleNamespace(entry_id="workspace-monitor", data=installed["data"])
        shared = {"session": Session()}
        hass.data["extaas_com"] = {workspace_entry.entry_id: {"entities": {}}, "_runtime": shared}
        monitor = coordinator.ExtaasCoordinator(hass, workspace_entry)
        connectivity = binary_sensor.WorkspaceConnectivity(monitor, workspace_entry)
        for response, expected in ((Response(), True), (Response(b"OK"), False),
                                   (Response(status=503), False), (asyncio.TimeoutError(), False),
                                   (Response(status=302), False), (Response(b" " * 4097), False),
                                   (Response(), True)):
            shared["session"] = Session(response)
            result = await monitor._async_update_data()
            assert result["heartbeat"] is expected
            assert connectivity.is_on is expected
            assert connectivity.available is True
        assert monitor.update_interval.total_seconds() == 30
        # Reproduce an existing X Entities tile tied to a legacy port. The
        # component update is approved in X Platform, not sent to that port.
        component = Path(root) / "custom_components" / "extaas_com"
        staged = component / "new_version"
        staged.mkdir(parents=True)
        for directory, version in ((component, "3.0.0"), (staged, "3.1.1")):
            (directory / "manifest.json").write_text(json.dumps({"domain": "extaas_com", "version": version}))
        entry = SimpleNamespace(entry_id="legacy-instance", data={"host": "172.30.232.1", "port": 3099})
        hass.data["extaas_com"] = {entry.entry_id: {"integration_updates": {}}}
        entity = update.ManagedIntegrationUpdateEntity(hass, entry, "extaas_com")
        await entity.async_update()
        assert entity.installed_version == entity.latest_version == "3.0.0"
        (staged / ".x-platform-stage").touch()
        await entity.async_update()
        assert entity.latest_version == "3.1.1"
        assert not entity.supported_features & UpdateEntityFeature.INSTALL
        assert "X Platform" in entity.release_summary
        try:
            await entity.async_install("3.1.1", False)
        except HomeAssistantError as error:
            assert "X Platform launcher" in str(error)
        else:
            raise AssertionError("The retired X Entities update action ran")
        await hass.async_stop()
    print("Native HA imports, authenticated publishing and synthetic Core setup flow accepted.")
asyncio.run(main())
