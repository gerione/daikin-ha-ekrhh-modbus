from . import OPTION_DEFAULTS, connection_data, endpoint
from .const import (
    CONF_ADDITIONAL_ZONE,
    DOMAIN,
    DEFAULT_NAME,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_ADDITIONAL_ZONE,
    CONF_MAX_POWER,
    CONF_MAX_WATER_TEMP,
    DEFAULT_MAX_POWER,
    DEFAULT_MAX_WATER_TEMP,
    CONF_ALTHERMA_VERSION,
    CONF_MODBUS_ADDRESS,
    DEFAULT_MODBUS_ADDRESS,
    CONF_CLIMATE_CONTROL,
    CLIMATE_CONTROL_ROOM,
    CLIMATE_CONTROL_LEAVING_WATER,
    DEFAULT_CLIMATE_CONTROL,
    CONF_RETURN_WATER_OFFSET,
    CONF_COMPRESSOR_ONLY,
    DEFAULT_RETURN_WATER_OFFSET,
)
from homeassistant import config_entries
from homeassistant.components.modbus import async_get_temporary_unit
from homeassistant.const import CONF_NAME, CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from modbus_connection import ModbusError, ModbusTcpParams
import ipaddress
import logging
import re
import voluptuous as vol

_LOGGER = logging.getLogger(__name__)

ALTHERMA_VERSIONS = ["Altherma 3 (EKRHH)", "Air2Air (EKRHH)", "Altherma 4"]

CLIMATE_CONTROL_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=[CLIMATE_CONTROL_ROOM, CLIMATE_CONTROL_LEAVING_WATER],
        translation_key=CONF_CLIMATE_CONTROL,
        mode=SelectSelectorMode.DROPDOWN,
    )
)

RETURN_WATER_OFFSET_SELECTOR = NumberSelector(
    NumberSelectorConfig(
        min=-5,
        max=5,
        step=0.1,
        unit_of_measurement="K",
        mode=NumberSelectorMode.BOX,
    )
)

PORT = vol.All(int, vol.Range(min=1, max=65535))
INTERVAL = vol.All(int, vol.Range(min=1))

CONNECTION_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=DEFAULT_PORT): PORT,
        vol.Required(CONF_MODBUS_ADDRESS, default=DEFAULT_MODBUS_ADDRESS): vol.All(
            int, vol.Range(min=1, max=247)
        ),
        vol.Required(CONF_ALTHERMA_VERSION, default=ALTHERMA_VERSIONS[0]): vol.In(
            ALTHERMA_VERSIONS
        ),
    }
)

OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_ADDITIONAL_ZONE, default=DEFAULT_ADDITIONAL_ZONE): bool,
        vol.Required(
            CONF_CLIMATE_CONTROL, default=DEFAULT_CLIMATE_CONTROL
        ): CLIMATE_CONTROL_SELECTOR,
        vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): INTERVAL,
        vol.Optional(CONF_MAX_POWER, default=DEFAULT_MAX_POWER): vol.All(
            int, vol.Range(min=2, max=20)
        ),
        vol.Optional(CONF_MAX_WATER_TEMP, default=DEFAULT_MAX_WATER_TEMP): vol.All(
            int, vol.Range(min=50, max=80)
        ),
        vol.Optional(
            CONF_RETURN_WATER_OFFSET, default=DEFAULT_RETURN_WATER_OFFSET
        ): RETURN_WATER_OFFSET_SELECTOR,
        vol.Optional(CONF_COMPRESSOR_ONLY, default=False): bool,
    }
)


DATA_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_NAME, default=DEFAULT_NAME): str,
        **CONNECTION_SCHEMA.schema,
        **OPTIONS_SCHEMA.schema,
    }
)


def host_valid(host):
    """Return True if hostname or IP address is valid."""
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        disallowed = re.compile(r"[^a-zA-Z\d\-]")
        return all(x and not disallowed.search(x) for x in host.split("."))


async def async_validate_connection(hass: HomeAssistant, data) -> str | None:
    """Read one register from the gateway, returning an error key on failure."""
    params = ModbusTcpParams(host=data[CONF_HOST], port=data[CONF_PORT])
    try:
        async with async_get_temporary_unit(
            hass, params, data[CONF_MODBUS_ADDRESS]
        ) as unit:
            if data[CONF_ALTHERMA_VERSION] == "Air2Air (EKRHH)":
                await unit.read_holding_registers(address=1000, count=1)
            else:
                await unit.read_input_registers(address=20, count=1)
    except (ModbusError, HomeAssistantError) as err:
        _LOGGER.debug("Could not reach %s:%s: %s", params.host, params.port, err)
        return "cannot_connect"
    return None


class OptionsFlowHandler(config_entries.OptionsFlowWithReload):
    """Edit preferences independently of the connection."""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )


class DaikinHaEkrhhModbusConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Configure a Daikin Modbus unit."""

    VERSION = 1
    MINOR_VERSION = 10
    CONNECTION_CLASS = config_entries.CONN_CLASS_LOCAL_POLL

    async def async_step_user(self, user_input=None):
        """Create an entry without using the network address as a unique ID."""
        return await self._async_connection_step("user", user_input)

    async def async_step_reconfigure(self, user_input=None):
        """Replace connection details without changing preferences or identity."""
        return await self._async_connection_step(
            "reconfigure", user_input, self._get_reconfigure_entry()
        )

    async def _async_connection_step(self, step_id, user_input, entry=None):
        errors = {}
        if user_input is not None:
            if not host_valid(user_input[CONF_HOST]):
                errors[CONF_HOST] = "invalid_host"
            else:
                data = connection_data(user_input)
                address = endpoint(data)
                changed = entry is None or endpoint(entry.data) != address
                if changed:
                    self._async_abort_entries_match(address)
                if error := await async_validate_connection(self.hass, data):
                    errors["base"] = error
                else:
                    # Another flow may have claimed this unit during the read.
                    if changed:
                        self._async_abort_entries_match(address)
                    if entry is not None:
                        return self.async_update_reload_and_abort(entry, data=data)
                    return self.async_create_entry(
                        title=user_input[CONF_NAME],
                        data=data,
                        options={key: user_input[key] for key in OPTION_DEFAULTS},
                    )

        schema = DATA_SCHEMA if entry is None else CONNECTION_SCHEMA
        suggested = user_input if entry is None else user_input or entry.data
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> OptionsFlowHandler:
        """Create the options flow."""
        return OptionsFlowHandler()
