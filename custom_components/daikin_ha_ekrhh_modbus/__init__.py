import ipaddress
import logging

from modbus_connection import ModbusTcpParams

from homeassistant.components.modbus import async_get_unit
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_NAME, CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)

from .coordinator import DaikinEKRHHModbusHub

from .const import (
    DOMAIN,
    CONF_MODBUS_ADDRESS,
    DEFAULT_MODBUS_ADDRESS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_ADDITIONAL_ZONE,
    DEFAULT_MAX_POWER,
    DEFAULT_MAX_WATER_TEMP,
    CONF_RETURN_WATER_OFFSET,
    DEFAULT_RETURN_WATER_OFFSET,
    CONF_COMPRESSOR_ONLY,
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


OPTION_DEFAULTS = {
    CONF_ADDITIONAL_ZONE: DEFAULT_ADDITIONAL_ZONE,
    CONF_CLIMATE_CONTROL: DEFAULT_CLIMATE_CONTROL,
    CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
    CONF_MAX_POWER: DEFAULT_MAX_POWER,
    CONF_MAX_WATER_TEMP: DEFAULT_MAX_WATER_TEMP,
    CONF_RETURN_WATER_OFFSET: DEFAULT_RETURN_WATER_OFFSET,
    CONF_COMPRESSOR_ONLY: False,
}


def endpoint(data) -> dict:
    """Return comparable connection fields, independent of model and name."""
    host = data[CONF_HOST]
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        host = host.lower().rstrip(".")
    return {
        CONF_HOST: host,
        CONF_PORT: data[CONF_PORT],
        CONF_MODBUS_ADDRESS: data.get(CONF_MODBUS_ADDRESS, DEFAULT_MODBUS_ADDRESS),
    }


def connection_data(data) -> dict:
    """Only these fields are needed to communicate with a unit."""
    return {**endpoint(data), CONF_ALTHERMA_VERSION: data[CONF_ALTHERMA_VERSION]}


async def async_setup_entry(hass: HomeAssistant, entry: DaikinEKRHHConfigEntry):
    """Set up a daikin_ekrhh mobus."""
    host = entry.data[CONF_HOST]
    name = entry.title
    port = entry.data[CONF_PORT]
    scan_interval = entry.options[CONF_SCAN_INTERVAL]
    additional_zone = entry.options[CONF_ADDITIONAL_ZONE]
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

    if config_entry.version == 1 and config_entry.minor_version < 10:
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

        if config_entry.minor_version < 9:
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

        # Before 1.10 the options flow duplicated the whole entry. Runtime
        # settings came from data, so prefer those if the copies disagree.
        options = {
            key: new_data.get(key, config_entry.options.get(key, default))
            for key, default in OPTION_DEFAULTS.items()
        }
        if options[CONF_SCAN_INTERVAL] < 1:
            options[CONF_SCAN_INTERVAL] = DEFAULT_SCAN_INTERVAL
        hass.config_entries.async_update_entry(
            config_entry,
            data=connection_data(new_data),
            options=options,
            unique_id=None,
            minor_version=10,
            version=1,
        )

    _LOGGER.debug(
        "Migration to configuration version %s.%s successful",
        config_entry.version,
        config_entry.minor_version,
    )

    return True
