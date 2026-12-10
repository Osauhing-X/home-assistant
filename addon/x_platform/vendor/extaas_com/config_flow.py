# config_flow.py
import logging
import asyncio
import aiohttp
import json
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from .workspace_health import workspace_health_url, is_workspace_health
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers.service_info.hassio import HassioServiceInfo

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

class ExtaasConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Config flow for Extaas devices."""

    VERSION = 1
    CONNECTION_CLASS = config_entries.CONN_CLASS_LOCAL_POLL

    def __init__(self):
        """Init flow data."""
        self._data = {}

    async def _verify_core(self, host, port):
        url = workspace_health_url(host, port)
        session = async_get_clientsession(self.hass)
        async with session.get(url, timeout=5, allow_redirects=False) as response:
            body = await response.content.read(4097)
            if response.status != 200 or len(body) > 4096 or not is_workspace_health(json.loads(body)):
                raise ValueError("Not a Workspace Core health response")

    async def async_step_hassio(self, discovery_info: HassioServiceInfo):
        """Offer the X Platform installation without silently creating an entry."""
        data = discovery_info.config
        try:
            host, port = data["host"], data["port"]
            await self._verify_core(host, port)
        except (ValueError, KeyError, TypeError, aiohttp.ClientError, asyncio.TimeoutError):
            return self.async_abort(reason="cannot_connect")
        await self.async_set_unique_id(f"workspace-core:{host.lower()}:{port}")
        self._abort_if_unique_id_configured()
        self._data = {"host": host, "port": port, "protocol": "workspace-core", "service_name": "X Platform"}
        self.context["title_placeholders"] = {"name": "X Platform"}
        return await self.async_step_hassio_confirm()

    async def async_step_hassio_confirm(self, user_input=None):
        """Keep Home Assistant's explicit confirmation step."""
        if not self._data:
            return self.async_abort(reason="missing_data")
        if user_input is not None:
            return self.async_create_entry(title="X Platform", data=dict(self._data))
        return self.async_show_form(
            step_id="hassio_confirm",
            description_placeholders={"host": self._data["host"], "port": str(self._data["port"])},
        )

    # =========================
    # USER SETUP
    # =========================
    async def async_step_user(self, user_input=None):
        """Configure a Workspace health monitor or an existing legacy node."""
        errors = {}
        if user_input is not None:
            values = dict(user_input)
            try:
                if values.get("protocol", "workspace-core") not in ("workspace-core", "legacy-node"):
                    raise ValueError("Invalid protocol")
                if not isinstance(values.get("service_name"), str) or not 1 <= len(values["service_name"].strip()) <= 100:
                    raise ValueError("Invalid service name")
                workspace_health_url(values["host"], values["port"])
                if values.get("protocol", "workspace-core") == "workspace-core":
                    await self._verify_core(values["host"], values["port"])
                    await self.async_set_unique_id(f"workspace-core:{values['host'].lower()}:{values['port']}")
                    self._abort_if_unique_id_configured()
                return self.async_create_entry(title=values["service_name"], data=values)
            except (ValueError, KeyError, aiohttp.ClientError, asyncio.TimeoutError):
                errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="user", errors=errors,
            data_schema=vol.Schema({
                vol.Required("service_name", default="Workspace Core"): str,
                vol.Required("host", default=""): str,
                vol.Required("port", default=3010): vol.All(int, vol.Range(min=1, max=65535)),
                vol.Required("protocol", default="workspace-core"): vol.In(["workspace-core", "legacy-node"]),
            }),
        )

    # =========================
    # ZEROCONF DISCOVERY (WITH CONFIRM)
    # =========================
    async def async_step_zeroconf(self, discovery_info):
        _LOGGER.debug("discovery info:", discovery_info)

        """Handle zeroconf discovery."""
        host = discovery_info.host
        port = discovery_info.port
        txt = discovery_info.properties or {}
        
        # decode bytes → str
        import json; props = {}
        # filter out key "data"
        data_key = next((k for k in txt if "data" in k), None)
        if data_key:
            try:  props = json.loads(txt[data_key])
            except Exception: _LOGGER.warning("Failed to parse zeroconf txt data: %s", txt["data"])
        else: props = {}

        hostname = props.get("hostname") or f"{host}:{port}"
        service_name = (props.get("service_name") or discovery_info.name).split("._")[0]

        _LOGGER.debug("Zeroconf discovered: %s:%s (%s)", host, port, service_name)

        # duplicate check (IP + PORT)
        for entry in self._async_current_entries():
            if entry.data.get("host") == host and entry.data.get("port") == port:
                return self.async_abort(reason="already_configured")

        # unique id
        unique_id = f"{host}:{port}"
        await self.async_set_unique_id(unique_id)
        self._abort_if_unique_id_configured()  # avoids ghost flow / UnknownFlow

        # UI jaoks (pealkiri)
        self.context["title_placeholders"] = {
            "name": f"{service_name} ({hostname})".strip() or "Extaas Node"}

        # salvesta ajutiselt
        self._data = {
            "hostname": hostname,
            "service_name": service_name,
            "host": host,
            "port": port }

        return await self.async_step_confirm()

    # =========================
    # CONFIRM SCREEN
    # =========================
    async def async_step_confirm(self, user_input=None):
        """Confirm discovered device with user."""
        # defensiivne check
        if not hasattr(self, "_data") or not self._data:
            return self.async_abort(reason="missing_data")

        if user_input is not None:
            self._data.update(user_input)
            return self.async_create_entry(
                title=self._data.get("hostname", "Extaas Node"),
                data=self._data,
            )

        return self.async_show_form(
            step_id="confirm",
            description_placeholders={
                "name": self._data.get("hostname", "Extaas Node"),
                "host": self._data.get("host", "unknown"),
                "port": self._data.get("port", 80), },
            data_schema=vol.Schema({
                vol.Required( "hostname", default=self._data.get("hostname", "Extaas Node") ): str,
                vol.Required( "host", default=self._data.get("host", "unknown") ): str,
                vol.Required( "port", default=self._data.get("port", 80) ): int, }),
        )