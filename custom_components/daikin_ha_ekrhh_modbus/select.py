from homeassistant.components.select import SelectEntity
from homeassistant.const import CONF_NAME
from homeassistant.exceptions import HomeAssistantError

from .const import (
    ALTHERMA_3_HOLDING_SELECT,
    ALTHERMA_3_HOLDING_SELECT_ADDITIONAL_ZONE,
    ALTHERMA_4_HOLDING_SELECT,
    ALTHERMA_4_HOLDING_SELECT_ADDITIONAL_ZONE,
    DAIKIN_A2A_SELECT_TYPES,
)
from .entity import DaikinEKRHHEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    hub_name = entry.data[CONF_NAME]
    hub = entry.runtime_data

    entities = []
    if not hub._is_air2air:
        if hub.altherma_version == "Altherma 3 (EKRHH)":
            select_infos = list(ALTHERMA_3_HOLDING_SELECT)
            if hub._additional_zone:
                select_infos.extend(ALTHERMA_3_HOLDING_SELECT_ADDITIONAL_ZONE)
        else:
            select_infos = list(ALTHERMA_4_HOLDING_SELECT)
            if hub._additional_zone:
                select_infos.extend(ALTHERMA_4_HOLDING_SELECT_ADDITIONAL_ZONE)
        for select_info in select_infos:
            entities.append(
                DaikinHAEKRHHModbusSelect(
                    hub_name,
                    hub,
                    select_info[2],
                    select_info[0] - 1,
                    select_info[6],
                    select_info[5],
                )
            )
    else:
        for select_info in DAIKIN_A2A_SELECT_TYPES:
            entities.append(
                DaikinHAEKRHHModbusSelect(
                    hub_name,
                    hub,
                    select_info[1],
                    select_info[2],
                    select_info[3],
                    None,  # No icon specified in DAIKIN_A2A_SELECT_TYPES
                )
            )
    async_add_entities(entities)

    return True


def get_key(my_dict, search):
    for k, v in my_dict.items():
        if v == search:
            return k
    return None


class DaikinHAEKRHHModbusSelect(DaikinEKRHHEntity, SelectEntity):
    """Represent a writable Modbus selection."""

    def __init__(self, device_name, hub, key, register, options, icon) -> None:
        """Initialize the selector."""
        super().__init__(device_name, hub, key, icon)
        self._register = register
        self._option_dict = options

        self._attr_options = list(options.values())

    @property
    def current_option(self) -> str | None:
        return self._option_dict.get(self._hub.data.get(self._key))

    async def async_select_option(self, option: str) -> None:
        """Change the selected option."""
        if not self._hub.checkAvailability(self._key):
            raise HomeAssistantError("This setting is unavailable on the unit")
        new_mode = get_key(self._option_dict, option)
        if new_mode is None or not await self._hub.async_write_register(
            self._register, new_mode
        ):
            raise HomeAssistantError(f"Could not select {option} for {self._key}")
        self._hub.data[self._key] = new_mode
        self.async_write_ha_state()
        await self.coordinator.async_request_refresh()
