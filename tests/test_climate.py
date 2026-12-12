"""Tests for the main zone climate entity."""

import pytest
from modbus_connection import ModbusConnectionError

from homeassistant.components.climate import (
    ATTR_CURRENT_TEMPERATURE,
    ATTR_HVAC_MODE,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    ATTR_TARGET_TEMP_STEP,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    HVACMode,
)
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .conftest import AIR2AIR, ALTHERMA_3, ALTHERMA_4, entity_id, make_entry, refresh, setup_entry


async def _call(hass: HomeAssistant, service: str, entity: str, **data) -> None:
    await hass.services.async_call(
        CLIMATE_DOMAIN, service, {ATTR_ENTITY_ID: entity, **data}, blocking=True
    )


@pytest.fixture
def altherma4_heating(unit):
    """An Altherma 4 heating to a 21 °C room setpoint."""
    unit.set_holding(3, 1)  # Heating
    unit.set_holding(4, 1)  # On
    unit.set_holding(76, 2100)
    unit.set_holding(77, 2500)
    unit.set_input(50, 2050)
    unit.set_input(84, 1200)
    unit.set_input(85, 2800)
    unit.set_input(86, 1800)
    unit.set_input(87, 3000)
    return unit


async def test_room_thermostat_state(hass: HomeAssistant, altherma4_heating) -> None:
    """The climate entity shows room temperature and room setpoint."""
    await setup_entry(hass, make_entry(ALTHERMA_4))
    state = hass.states.get(entity_id(hass, "climate", "main_zone"))
    assert state.state == HVACMode.HEAT
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 20.5
    assert state.attributes[ATTR_TEMPERATURE] == 21.0
    assert state.attributes[ATTR_MIN_TEMP] == 12.0
    assert state.attributes[ATTR_MAX_TEMP] == 28.0
    assert state.attributes[ATTR_TARGET_TEMP_STEP] == 0.1


async def test_set_room_temperature(hass: HomeAssistant, altherma4_heating) -> None:
    """Setting a temperature writes the room setpoint of the current mode."""
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone")

    await _call(hass, SERVICE_SET_TEMPERATURE, climate, temperature=21.5)
    assert altherma4_heating.writes == [("register", 75, 2150)]
    assert hass.states.get(climate).attributes[ATTR_TEMPERATURE] == 21.5


async def test_switch_modes(hass: HomeAssistant, altherma4_heating) -> None:
    """Modes write the operation mode and on/off registers as needed."""
    unit = altherma4_heating
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone")

    await _call(hass, SERVICE_SET_HVAC_MODE, climate, hvac_mode=HVACMode.COOL)
    assert unit.writes == [("register", 2, 2)]
    state = hass.states.get(climate)
    assert state.state == HVACMode.COOL
    assert state.attributes[ATTR_TEMPERATURE] == 25.0
    assert state.attributes[ATTR_MIN_TEMP] == 18.0

    unit.writes.clear()
    await _call(hass, SERVICE_SET_HVAC_MODE, climate, hvac_mode=HVACMode.OFF)
    assert unit.writes == [("register", 3, 0)]
    assert hass.states.get(climate).state == HVACMode.OFF

    unit.writes.clear()
    await _call(hass, SERVICE_TURN_ON, climate)
    assert unit.writes == [("register", 3, 1)]
    assert hass.states.get(climate).state == HVACMode.COOL

    unit.writes.clear()
    await _call(hass, SERVICE_TURN_OFF, climate)
    await _call(hass, SERVICE_SET_HVAC_MODE, climate, hvac_mode=HVACMode.HEAT)
    assert unit.writes == [("register", 3, 0), ("register", 2, 1), ("register", 3, 1)]
    assert hass.states.get(climate).state == HVACMode.HEAT


async def test_auto_uses_a_range(hass: HomeAssistant, altherma4_heating) -> None:
    """Daikin Auto shows and sets the heating and cooling setpoints as a range."""
    altherma4_heating.set_holding(3, 0)
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone")

    state = hass.states.get(climate)
    assert state.state == HVACMode.HEAT_COOL
    assert state.attributes[ATTR_TARGET_TEMP_LOW] == 21.0
    assert state.attributes[ATTR_TARGET_TEMP_HIGH] == 25.0
    assert state.attributes[ATTR_MIN_TEMP] == 12.0
    assert state.attributes[ATTR_MAX_TEMP] == 30.0

    await _call(
        hass,
        SERVICE_SET_TEMPERATURE,
        climate,
        target_temp_low=20,
        target_temp_high=24,
    )
    assert altherma4_heating.writes == [("register", 75, 2000), ("register", 76, 2400)]


async def test_leaving_water_control(hass: HomeAssistant, unit) -> None:
    """With leaving water control the entity uses the water setpoints."""
    unit.set_holding(3, 1)
    unit.set_holding(4, 1)
    unit.set_holding(1, 35)
    unit.set_input(41, 3400)
    unit.set_input(54, 2500)
    unit.set_input(55, 5500)
    await setup_entry(hass, make_entry(ALTHERMA_3, climate_control="leaving_water"))
    climate = entity_id(hass, "climate", "main_zone")

    state = hass.states.get(climate)
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] == 34.0
    assert state.attributes[ATTR_TEMPERATURE] == 35
    assert state.attributes[ATTR_MIN_TEMP] == 25.0
    assert state.attributes[ATTR_MAX_TEMP] == 55.0
    assert state.attributes[ATTR_TARGET_TEMP_STEP] == 1

    await _call(hass, SERVICE_SET_TEMPERATURE, climate, temperature=40)
    assert unit.writes == [("register", 0, 40)]


async def test_altherma3_room_limits_from_table(hass: HomeAssistant, unit) -> None:
    """Without limit registers the register table limits apply."""
    unit.set_holding(3, 1)
    unit.set_holding(4, 1)
    unit.set_holding(6, 21)
    await setup_entry(hass, make_entry(ALTHERMA_3))
    state = hass.states.get(entity_id(hass, "climate", "main_zone"))
    assert state.attributes[ATTR_TEMPERATURE] == 21
    assert state.attributes[ATTR_MIN_TEMP] == 12
    assert state.attributes[ATTR_MAX_TEMP] == 30


async def test_set_temperature_and_mode(hass: HomeAssistant, altherma4_heating) -> None:
    """A mode passed with the temperature is applied first."""
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone")
    await _call(
        hass,
        SERVICE_SET_TEMPERATURE,
        climate,
        temperature=24,
        hvac_mode=HVACMode.COOL,
    )
    assert altherma4_heating.writes == [("register", 2, 2), ("register", 76, 2400)]


async def test_failed_write_raises(hass: HomeAssistant, altherma4_heating) -> None:
    """A write the unit does not accept is reported to the user."""
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone")
    altherma4_heating.error = ModbusConnectionError("unreachable")
    with pytest.raises(HomeAssistantError):
        await _call(hass, SERVICE_SET_TEMPERATURE, climate, temperature=22)


async def test_no_climate_for_air2air(hass: HomeAssistant, unit) -> None:
    """Air2Air units have no climate entity."""
    await setup_entry(hass, make_entry(AIR2AIR))
    assert hass.states.async_entity_ids(CLIMATE_DOMAIN) == []


@pytest.mark.parametrize("version", [ALTHERMA_3, ALTHERMA_4])
async def test_main_offset(hass: HomeAssistant, unit, version) -> None:
    """The main zone offset thermostat writes holding 54/55 on both models."""
    unit.set_holding(3, 1)
    unit.set_holding(4, 1)
    unit.set_holding(54, -2)
    unit.set_holding(55, 3)
    await setup_entry(hass, make_entry(version, climate_control="leaving_water"))
    climate = entity_id(hass, "climate", "main_zone_lwt_offset")

    state = hass.states.get(climate)
    assert state.state == HVACMode.HEAT
    assert state.attributes["hvac_modes"] == [HVACMode.HEAT]
    assert state.attributes[ATTR_TEMPERATURE] == -2
    assert state.attributes[ATTR_MIN_TEMP] == -10
    assert state.attributes[ATTR_MAX_TEMP] == 10
    assert state.attributes[ATTR_TARGET_TEMP_STEP] == 1
    assert state.attributes[ATTR_CURRENT_TEMPERATURE] is None

    await _call(hass, SERVICE_SET_TEMPERATURE, climate, temperature=-4)
    assert unit.writes == [("register", 53, -4 & 0xFFFF)]
    assert hass.states.get(climate).attributes[ATTR_TEMPERATURE] == -4


async def test_offset_follows_cooling(hass: HomeAssistant, unit) -> None:
    """While the unit cools, the offset thermostat uses the cooling register."""
    unit.set_holding(3, 2)  # Cooling
    unit.set_holding(4, 1)
    unit.set_holding(55, 3)
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone_lwt_offset")
    assert hass.states.get(climate).attributes[ATTR_TEMPERATURE] == 3
    await _call(hass, SERVICE_SET_TEMPERATURE, climate, temperature=1)
    assert unit.writes == [("register", 54, 1)]


async def test_offset_does_not_switch_modes(hass: HomeAssistant, unit) -> None:
    """The offset thermostat leaves mode and power to the main zone entity."""
    unit.set_holding(3, 1)
    unit.set_holding(4, 1)
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone_lwt_offset")
    with pytest.raises(HomeAssistantError):
        await _call(hass, SERVICE_SET_HVAC_MODE, climate, hvac_mode=HVACMode.OFF)
    with pytest.raises(HomeAssistantError):
        await _call(hass, SERVICE_TURN_OFF, climate)
    assert unit.writes == []


async def test_offset_auto_uses_a_range(hass: HomeAssistant, unit) -> None:
    """In Daikin Auto both offsets are set as a range."""
    unit.set_holding(3, 0)
    unit.set_holding(4, 1)
    await setup_entry(hass, make_entry(ALTHERMA_4))
    climate = entity_id(hass, "climate", "main_zone_lwt_offset")
    await _call(
        hass, SERVICE_SET_TEMPERATURE, climate, target_temp_low=-1, target_temp_high=2
    )
    assert unit.writes == [("register", 53, -1 & 0xFFFF), ("register", 54, 2)]


@pytest.mark.parametrize("version", [ALTHERMA_3, ALTHERMA_4])
async def test_additional_zone_offset(hass: HomeAssistant, unit, version) -> None:
    """With the additional zone enabled its offset thermostat writes 66/67."""
    unit.set_holding(3, 1)
    unit.set_holding(4, 1)
    unit.set_holding(66, 1)
    await setup_entry(hass, make_entry(version, additional_zone=True))
    climate = entity_id(hass, "climate", "additional_zone_lwt_offset")
    assert hass.states.get(climate).attributes[ATTR_TEMPERATURE] == 1
    await _call(hass, SERVICE_SET_TEMPERATURE, climate, temperature=5)
    assert unit.writes == [("register", 65, 5)]


async def test_no_additional_zone_offset_by_default(hass: HomeAssistant, unit) -> None:
    """Without the additional zone only the main zone entities exist."""
    await setup_entry(hass, make_entry(ALTHERMA_3, climate_control="leaving_water"))
    assert sorted(hass.states.async_entity_ids(CLIMATE_DOMAIN)) == sorted(
        [
            entity_id(hass, "climate", "main_zone"),
            entity_id(hass, "climate", "main_zone_lwt_offset"),
        ]
    )


@pytest.mark.parametrize("low,high", [(15, 17), (29, 30)])
async def test_auto_validates_both_before_writing(hass, altherma4_heating, low, high):
    altherma4_heating.set_holding(3, 0)
    await setup_entry(hass, make_entry())
    climate = entity_id(hass, "climate", "main_zone")
    with pytest.raises(HomeAssistantError):
        await _call(
            hass, SERVICE_SET_TEMPERATURE, climate,
            target_temp_low=low, target_temp_high=high,
        )
    assert altherma4_heating.writes == []


async def test_heating_only_altherma3(hass, unit):
    """Issue 40: ETBH16EF9W returns 0x7FFE instead of a writable mode."""
    unit.set_holding(3, 0x7FFE)
    unit.set_input(38, 1)
    unit.set_holding(4, 1)
    unit.set_holding(6, 21)
    entry = make_entry(ALTHERMA_3, additional_zone=True)
    await setup_entry(hass, entry)
    mode = entity_id(hass, "select", "altherma3_holding_3")
    climate = entity_id(hass, "climate", "main_zone")
    main = entity_id(hass, "climate", "main_zone_lwt_offset")
    extra = entity_id(hass, "climate", "additional_zone_lwt_offset")
    assert hass.states.get(mode).state == STATE_UNAVAILABLE
    for entity in (climate, main, extra):
        assert hass.states.get(entity).state == HVACMode.HEAT
    assert hass.states.get(climate).attributes["hvac_modes"] == [HVACMode.OFF, HVACMode.HEAT]
    assert hass.states.get(climate).attributes[ATTR_TEMPERATURE] == 21
    for unsupported in (HVACMode.COOL, HVACMode.HEAT_COOL):
        with pytest.raises(HomeAssistantError):
            await _call(hass, SERVICE_SET_HVAC_MODE, climate, hvac_mode=unsupported)
    await _call(hass, SERVICE_SET_HVAC_MODE, climate, hvac_mode=HVACMode.OFF)
    assert hass.states.get(climate).state == HVACMode.OFF
    await _call(hass, SERVICE_SET_HVAC_MODE, climate, hvac_mode=HVACMode.HEAT)
    await _call(hass, SERVICE_SET_TEMPERATURE, climate, temperature=22)
    await _call(hass, SERVICE_SET_TEMPERATURE, main, temperature=2)
    await _call(hass, SERVICE_SET_TEMPERATURE, extra, temperature=3)
    assert unit.writes == [
        ("register", 3, 0), ("register", 3, 1), ("register", 5, 22),
        ("register", 53, 2), ("register", 65, 3),
    ]

    # A missing input must invalidate the fallback. A real mode takes priority.
    unit.set_input(38, 32767)
    await refresh(hass, entry)
    assert hass.states.get(climate).state == STATE_UNAVAILABLE
    unit.set_input(38, 1)
    unit.set_holding(3, 0)
    await refresh(hass, entry)
    assert hass.states.get(climate).state == HVACMode.HEAT_COOL
    assert HVACMode.COOL in hass.states.get(climate).attributes["hvac_modes"]


@pytest.mark.parametrize("model,raw", [(ALTHERMA_3, 32765), (ALTHERMA_3, 32767), (ALTHERMA_4, 32766)])
async def test_no_false_heating_only_detection(hass, unit, model, raw):
    unit.set_holding(3, raw)
    unit.set_holding(4, 1)
    unit.set_input(38, 1)
    await setup_entry(hass, make_entry(model))
    climate = entity_id(hass, "climate", "main_zone")
    assert hass.states.get(climate).state == STATE_UNAVAILABLE
