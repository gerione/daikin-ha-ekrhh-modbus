import ipaddress
import logging

from modbus_connection import ModbusTcpParams

from homeassistant.components.modbus import async_get_unit
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, device_registry as dr, entity_registry as er
from .coordinator import DaikinEKRHHModbusHub

from .const import (
    DOMAIN,
    CONF_MODBUS_ADDRESS,
    DEFAULT_MODBUS_ADDRESS,
    DEFAULT_SCAN_INTERVAL,
    CONF_MAX_POWER,
    CONF_MAX_WATER_TEMP,
    CONF_ADDITIONAL_ZONE,
    CONF_ISAIR2AIR,
    CONF_ALTHERMA_VERSION,
    CONF_CLIMATE_CONTROL,
    DEFAULT_CLIMATE_CONTROL,
)

_LOGGER = logging.getLogger(__name__)


PLATFORMS = [
    "binary_sensor",
    "climate",
    "number",
    "select",
    "sensor",
    "switch",
    "water_heater",
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type DaikinEKRHHConfigEntry = ConfigEntry[DaikinEKRHHModbusHub]


def connection_id(data) -> str:
    """Identify a Modbus unit independently of its display name."""
    host = data[CONF_HOST]
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        host = host.lower().rstrip(".")
    unit = data.get(CONF_MODBUS_ADDRESS, DEFAULT_MODBUS_ADDRESS)
    return f"{host}:{data[CONF_PORT]}:{unit}"


async def async_setup_entry(hass: HomeAssistant, entry: DaikinEKRHHConfigEntry):
    """Set up a daikin_ekrhh mobus."""
    host = entry.data[CONF_HOST]
    name = entry.data[CONF_NAME]
    port = entry.data[CONF_PORT]
    scan_interval = entry.data[CONF_SCAN_INTERVAL]
    additional_zone = entry.data[CONF_ADDITIONAL_ZONE]
    altherma_version = entry.data[CONF_ALTHERMA_VERSION]
    is_air2air = altherma_version == "Air2Air (EKRHH)"

    # The modbus integration owns the connection and shares it with any other
    # integration talking to the same gateway; it is released on unload.
    unit = async_get_unit(
        hass,
        entry,
        ModbusTcpParams(host=host, port=port),
        entry.data.get(CONF_MODBUS_ADDRESS, DEFAULT_MODBUS_ADDRESS),
    )

    hub = DaikinEKRHHModbusHub(
        hass,
        entry,
        name,
        unit,
        scan_interval,
        additional_zone,
        is_air2air,
        altherma_version,
    )
    await hub.async_config_entry_first_refresh()
    entry.runtime_data = hub

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: DaikinEKRHHConfigEntry):
    """Unload daikin_ekrhh mobus entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass, config_entry: ConfigEntry):
    """Migrate old entry."""
    _LOGGER.debug(
        "Migrating configuration from version %s.%s",
        config_entry.version,
        config_entry.minor_version,
    )

    if config_entry.version > 1:
        # This means the user has downgraded from a future version
        return False

    if config_entry.version == 1:
        new_data = {**config_entry.data}
        if config_entry.minor_version < 2:
            new_data[CONF_ISAIR2AIR] = False

        if config_entry.minor_version < 3:
            new_data[CONF_MAX_POWER] = 20
            new_data[CONF_MAX_WATER_TEMP] = 60

        # Older migrations stored minor version 3, so this step can run again on
        # an entry that already holds a converted value; leave those untouched.
        if config_entry.minor_version < 5 and new_data.get(
            CONF_ALTHERMA_VERSION
        ) not in ("Altherma 3 (EKRHH)", "Air2Air (EKRHH)", "Altherma 4"):
            if CONF_ISAIR2AIR in config_entry.data and config_entry.data[CONF_ISAIR2AIR]:
                new_data[CONF_ALTHERMA_VERSION] = "Air2Air (EKRHH)"
            elif config_entry.data.get(CONF_ALTHERMA_VERSION) == "4":
                new_data[CONF_ALTHERMA_VERSION] = "Altherma 4"
            else:
                new_data[CONF_ALTHERMA_VERSION] = "Altherma 3 (EKRHH)"

        if config_entry.minor_version < 6:
            new_data.setdefault(CONF_MODBUS_ADDRESS, DEFAULT_MODBUS_ADDRESS)

        if config_entry.minor_version < 7:
            # The Air2Air power limit number had a stray space in its key.
            @callback
            def _fix_power_limit_id(entity_entry: er.RegistryEntry):
                if entity_entry.domain == "number" and entity_entry.unique_id.endswith(
                    "_ Power_limit_for_Demand_Control"
                ):
                    return {
                        "new_unique_id": entity_entry.unique_id.replace(
                            "_ Power_limit", "_Power_limit"
                        )
                    }
                return None

            await er.async_migrate_entries(
                hass, config_entry.entry_id, _fix_power_limit_id
            )

        if config_entry.minor_version < 8:
            new_data.setdefault(CONF_CLIMATE_CONTROL, DEFAULT_CLIMATE_CONTROL)

        if config_entry.minor_version < 9:
            if new_data.get(CONF_SCAN_INTERVAL, 0) < 1:
                new_data[CONF_SCAN_INTERVAL] = DEFAULT_SCAN_INTERVAL
            uid = connection_id(new_data)
            if any(
                other.entry_id != config_entry.entry_id and other.unique_id == uid
                for other in hass.config_entries.async_entries(DOMAIN)
            ):
                _LOGGER.error("Modbus unit %s is already configured", uid)
                return False

            name = new_data[CONF_NAME]
            entry_id = config_entry.entry_id

            @callback
            def _migrate_identity(entity: er.RegistryEntry):
                if entity.unique_id.startswith(f"{name}_"):
                    key = entity.unique_id.removeprefix(f"{name}_")
                    return {"new_unique_id": f"{entry_id}_{key}"}
                return None

            await er.async_migrate_entries(hass, entry_id, _migrate_identity)
            devices = dr.async_get(hass)
            legacy = (DOMAIN, name)
            for device in dr.async_entries_for_config_entry(devices, entry_id):
                if legacy not in device.identifiers:
                    continue
                devices.async_update_device(
                    device.id,
                    new_identifiers=(device.identifiers - {legacy}) | {(DOMAIN, entry_id)},
                )

        hass.config_entries.async_update_entry(
            config_entry,
            data=new_data,
            unique_id=connection_id(new_data),
            minor_version=9,
            version=1,
        )

    _LOGGER.debug(
        "Migration to configuration version %s.%s successful",
        config_entry.version,
        config_entry.minor_version,
    )

    return True
