"""Tests for the config and options flows."""

from unittest.mock import patch

import pytest
import voluptuous as vol
from modbus_connection import ModbusConnectionError

from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.daikin_ha_ekrhh_modbus.config_flow import (
    CONNECTION_SCHEMA,
    DATA_SCHEMA,
    OPTIONS_SCHEMA,
)
from custom_components.daikin_ha_ekrhh_modbus.const import (
    CONF_ADDITIONAL_ZONE,
    CONF_COMPRESSOR_ONLY,
    CONF_ALTHERMA_VERSION,
    CONF_MAX_POWER,
    CONF_MODBUS_ADDRESS,
    CONF_RETURN_WATER_OFFSET,
    DOMAIN,
)

from .conftest import (
    AIR2AIR, ALTHERMA_4, DEVICE_NAME, HOST, entry_data, entry_options, make_entry, setup_entry,
)

USER_INPUT = {
    CONF_NAME: DEVICE_NAME,
    CONF_HOST: HOST,
    CONF_PORT: 502,
    CONF_MODBUS_ADDRESS: 1,
    CONF_ALTHERMA_VERSION: ALTHERMA_4,
    CONF_ADDITIONAL_ZONE: False,
}


@pytest.fixture(autouse=True)
def skip_setup():
    """Keep the flow tests from setting the entry up."""
    with patch(
        "custom_components.daikin_ha_ekrhh_modbus.async_setup_entry",
        return_value=True,
    ):
        yield


async def _start(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    return result


@pytest.mark.parametrize("host", [HOST, "fd00::50", "heatpump.local"])
async def test_user_flow_creates_entry(hass: HomeAssistant, unit, host) -> None:
    """IPv4, IPv6 and host names are accepted once the unit answers."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_HOST: host}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == DEVICE_NAME
    assert result["data"][CONF_HOST] == host
    entry = result["result"]
    assert entry.unique_id is None
    assert entry.minor_version == 10
    assert dict(entry.data) == {**entry_data(), CONF_HOST: host}
    assert set(entry.options) == set(entry_options())
    assert entry.options[CONF_ADDITIONAL_ZONE] is False
    assert entry.options[CONF_RETURN_WATER_OFFSET] == 0.0
    assert entry.options[CONF_COMPRESSOR_ONLY] is False


async def test_user_flow_rejects_invalid_host(hass: HomeAssistant, unit) -> None:
    """A host that is neither an IP address nor a host name is refused."""
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {**USER_INPUT, CONF_HOST: "not a host"}
    )
    assert result["type"] is FlowResultType.FORM
    assert CONF_HOST in result["errors"]
    result = await hass.config_entries.flow.async_configure(result["flow_id"], USER_INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id is None


async def test_user_flow_cannot_connect(hass: HomeAssistant, unit) -> None:
    """An unreachable unit shows an error, and the user can try again."""
    unit.error = ModbusConnectionError("unreachable")
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    unit.error = None
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_aborts_when_configured(hass: HomeAssistant, unit) -> None:
    """The same host cannot be added twice."""
    make_entry().add_to_hass(hass)
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_do_not_change_connection(hass, unit):
    entry = make_entry()
    await setup_entry(hass, entry)
    unit.error = ModbusConnectionError("offline")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert set(result["data_schema"].schema) == set(entry_options())
    options = {
        **entry_options(True, "leaving_water"),
        CONF_MAX_POWER: 10,
        CONF_RETURN_WATER_OFFSET: -0.9,
        CONF_COMPRESSOR_ONLY: True,
    }
    result = await hass.config_entries.options.async_configure(result["flow_id"], options)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert dict(entry.data) == entry_data()
    assert dict(entry.options) == options
    assert entry.unique_id is None


async def _reconfigure(hass, entry):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert set(result["data_schema"].schema) == set(entry_data())
    return result["flow_id"]


async def test_reconfigure_recovers_and_preserves_options(hass, unit):
    entry = make_entry(additional_zone=True)
    await setup_entry(hass, entry)
    flow = await _reconfigure(hass, entry)
    data = {**entry_data(), CONF_HOST: "192.168.1.60", CONF_PORT: 1502, CONF_MODBUS_ADDRESS: 2}
    for bad_host, errors in [("bad host", {CONF_HOST: "invalid_host"}), (HOST, {"base": "cannot_connect"})]:
        unit.error = ModbusConnectionError("offline")
        result = await hass.config_entries.flow.async_configure(flow, {**data, CONF_HOST: bad_host})
        assert result["errors"] == errors
        assert dict(entry.data) == entry_data()
    unit.error = None
    result = await hass.config_entries.flow.async_configure(flow, data)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert dict(entry.data) == data
    assert dict(entry.options) == entry_options(True)
    assert entry.title == DEVICE_NAME
    assert entry.unique_id is None
    # The old address is no longer reserved.
    start = await _start(hass)
    created = await hass.config_entries.flow.async_configure(start["flow_id"], USER_INPUT)
    assert created["type"] is FlowResultType.CREATE_ENTRY


async def test_reconfigure_same_endpoint(hass, unit):
    entry = make_entry()
    await setup_entry(hass, entry)
    flow = await _reconfigure(hass, entry)
    result = await hass.config_entries.flow.async_configure(flow, entry_data(AIR2AIR))
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_ALTHERMA_VERSION] == AIR2AIR
    assert entry.unique_id is None


@pytest.mark.parametrize("changes", [{CONF_MODBUS_ADDRESS: 2}, {CONF_PORT: 1502}])
async def test_multiple_units_and_duplicate_reconfiguration(hass, unit, changes):
    first = make_entry()
    await setup_entry(hass, first)
    start = await _start(hass)
    result = await hass.config_entries.flow.async_configure(
        start["flow_id"], {**USER_INPUT, **changes}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id is None
    flow = await _reconfigure(hass, first)
    result = await hass.config_entries.flow.async_configure(flow, {**entry_data(), **changes})
    assert result["reason"] == "already_configured"
    assert dict(first.data) == entry_data()


@pytest.mark.parametrize("host,alias", [
    ("HeatPump.Local", "heatpump.local"), ("fd00:0:0:0:0:0:0:50", "fd00::50"),
])
async def test_normalized_duplicate(hass, unit, host, alias):
    for address, expected in [(host, FlowResultType.CREATE_ENTRY), (alias, FlowResultType.ABORT)]:
        start = await _start(hass)
        result = await hass.config_entries.flow.async_configure(
            start["flow_id"], {**USER_INPUT, CONF_HOST: address}
        )
        assert result["type"] is expected
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize("schema", [DATA_SCHEMA, CONNECTION_SCHEMA])
@pytest.mark.parametrize("port", [0, 65536])
def test_invalid_port(schema, port):
    schema(entry_data())
    with pytest.raises(vol.Invalid):
        schema({**entry_data(), CONF_PORT: port})


@pytest.mark.parametrize("interval", [0, -1])
def test_invalid_polling_interval(interval):
    with pytest.raises(vol.Invalid):
        OPTIONS_SCHEMA({**entry_options(), CONF_SCAN_INTERVAL: interval})
