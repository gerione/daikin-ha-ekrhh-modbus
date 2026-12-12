"""Coordinator for Modbus HA EKRHH integration."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from modbus_connection import ModbusError, ModbusExceptionError, ModbusUnit
from modbus_connection.decode import decode_int16

from .const import (
    ALTHERMA_4_HOLDING_ADDITIONAL_ZONE,
    ALTHERMA_4_HOLDING_SELECT,
    ALTHERMA_4_HOLDING_SELECT_ADDITIONAL_ZONE,
    DOMAIN,
    ALTHERMA_3_HOLDING,
    ALTHERMA_3_HOLDING_ADDITIONAL_ZONE,
    ALTHERMA_3_HOLDING_SELECT,
    ALTHERMA_3_HOLDING_SELECT_ADDITIONAL_ZONE,
    ALTHERMA_3_INPUT,
    ALTHERMA_3_INPUT_ADDITIONAL_ZONE,
    ALTHERMA_3_INPUT_BINARY,
    ALTHERMA_4_COILS,
    ALTHERMA_4_COILS_ADDITIONAL_ZONE,
    ALTHERMA_4_HOLDING,
    ALTHERMA_4_INPUT,
    ALTHERMA_4_INPUT_BINARY,
    ALTHERMA_4_INPUT_ADDITIONAL_ZONE,
    ALTHERMA_4_DISCRETE_INPUTS,
    ALTHERMA_4_DISCRETE_INPUTS_ADDITIONAL_ZONE,
    FAULT_CODE_SENSOR,
    NO_SUB_CODE,
    UNAVAILABLE_RAW_VALUES,
)

_LOGGER = logging.getLogger(__name__)

ERROR_KEYS = {
    f"{DOMAIN}_{model}_input_{address}"
    for model in ("altherma3", "altherma4")
    for address in (21, 22, 23)
}


def _response_details(err: Exception) -> str:
    """Describe the raw reply behind a rejected request, if the error kept it.

    A device that answers a write with something other than the expected echo
    raises an error whose cause holds the reply; showing it tells what the
    device did instead (e.g. answered with the value it kept).
    """
    cause = err
    while cause is not None:
        response = getattr(cause, "response_bytes", None)
        if response is not None:
            details = f" (device responded with {bytes(response).hex(' ')}"
            # A write single register/coil reply is function code, address, value.
            if len(response) == 5 and response[0] in (0x05, 0x06):
                address = int.from_bytes(response[1:3], "big")
                value = int.from_bytes(response[3:5], "big")
                details += f": address {address}, value {value}"
            return details + ")"
        cause = cause.__cause__
    return ""


class DaikinEKRHHModbusHub(DataUpdateCoordinator):
    """Poll the heat pump over a Modbus unit shared through the modbus integration."""

    def __init__(
        self,
        hass,
        entry,
        name,
        unit: ModbusUnit,
        scan_interval,
        additional_zone,
        is_air2air,
        altherma_version,
    ) -> None:
        """Initialize the Modbus hub."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=scan_interval),
        )
        self._hass = hass
        self._unit = unit
        self._name = name
        self._scan_interval = timedelta(seconds=scan_interval)
        self._additional_zone = additional_zone
        self._is_air2air = is_air2air
        self._unsub_interval_method = None
        self._sensors = []
        self.data = {}
        self._unavailable_values = {}
        self.altherma_version = altherma_version

    def checkAvailability(self, key):
        """Return False for values the unit reported as not available."""
        return key not in self._unavailable_values

    @property
    def heating_only(self) -> bool:
        """EKRHH guide §9, holding 3 (a): heating-only units return 32766."""
        return (
            self._unavailable_values.get(f"{DOMAIN}_altherma3_holding_3") == 32766
            and self.data.get(f"{DOMAIN}_altherma3_input_38") == 1
        )

    def _store(self, data, unavailable, key, fmt, raw):
        """Decode one register of a register table and store its value."""
        # The error registers carry their own meaning in every value.
        if raw in UNAVAILABLE_RAW_VALUES and key not in ERROR_KEYS:
            unavailable[key] = raw
            return
        if fmt == "INT16":
            data[key] = raw
        elif fmt == "TEMP16":
            data[key] = self.calculate_temp(raw)
        elif fmt == "POW16":
            data[key] = self.calculate_power(raw)
        elif fmt == "FLOW16":
            data[key] = raw / 100.0
        elif fmt == "TEXT16":
            data[key] = chr((raw >> 8) & 0xFF) + chr(raw & 0xFF)

    def _fault_code(self, data, model):
        """Combine error code and sub code the way the unit displays them."""
        if data.get(f"{DOMAIN}_{model}_input_21") == 0:
            return "No error"
        code = data.get(f"{DOMAIN}_{model}_input_22", "").strip("\x00 ")
        if not code:
            return None
        sub_code = data.get(f"{DOMAIN}_{model}_input_23")
        if sub_code is None or sub_code == NO_SUB_CODE:
            return code
        return f"{code}-{sub_code:02d}"

    def calculate_value(self, value, sf):
        return value * 10**sf

    def calculate_temp(self, value):
        # Scaling: /100, Range –327.68~327.67°C
        return value * 1.0 / 100.0

    def calculate_power(self, value):
        # Scaling: /100, Range –327.68~327.67 kW
        return value * 1.0 / 100.0

    async def _read_int16(self, read, address, count):
        """Read a block of registers and decode each one as a signed 16-bit value."""
        registers = await read(address=address, count=count)
        return [decode_int16([register]) for register in registers]

    async def async_write_register(self, address, value) -> bool:
        """Write one holding register, returning whether the device accepted it."""
        _LOGGER.debug("Writing %s to holding register %s", value, address)
        try:
            await self._unit.write_register(address, value)
        except ModbusError as err:
            _LOGGER.error(
                "Could not write %s to register %s: %s%s",
                value,
                address,
                err,
                _response_details(err),
            )
            return False
        return True

    async def async_write_value(self, address, fmt, value) -> bool:
        """Encode a value in a register table format and write it."""
        if fmt in ("POW16", "TEMP16"):
            payload = round(value * 100)
        elif fmt == "INT16":
            payload = int(value)
        else:
            _LOGGER.error("Invalid encoding format %s for register %s", fmt, address)
            return False
        # Two's complement for negative numbers.
        return await self.async_write_register(address, payload & 0xFFFF)

    async def async_write_coil(self, address, value) -> bool:
        """Write one coil, returning whether the device accepted it."""
        _LOGGER.debug("Writing %s to coil %s", value, address)
        try:
            await self._unit.write_coil(address, value)
        except ModbusError as err:
            _LOGGER.error(
                "Could not write %s to coil %s: %s%s",
                value,
                address,
                err,
                _response_details(err),
            )
            return False
        return True

    async def _async_update_data(self):
        """Read all registers block by block."""
        # Keep the last complete snapshot intact if any block fails.
        unavailable = {}
        try:
            data = await self._async_read_all(unavailable)
        except (ModbusExceptionError, ModbusError) as err:
            raise UpdateFailed(f"Error communicating with the Daikin unit: {err}") from err
        self._unavailable_values = unavailable
        return data

    async def _async_read_all(self, unavailable):
        data = {}
        # Read only air2air data, which is limited right now
        if self._is_air2air:
            decoded_values = await self._read_int16(
                self._unit.read_holding_registers, 1000, 2
            )
            self._store(
                data, unavailable, "A2A_Smart_Grid_operation_mode", "INT16", decoded_values[0]
            )
            self._store(
                data, unavailable, "Power_limit_for_Demand_Control", "POW16", decoded_values[1]
            )
            return data

        if self.altherma_version != "Altherma 3 (EKRHH)":
            ALL_HOLDING = []
            ALL_HOLDING.extend(ALTHERMA_4_HOLDING)
            ALL_HOLDING.extend(ALTHERMA_4_HOLDING_SELECT)
            if self._additional_zone:
                ALL_HOLDING.extend(ALTHERMA_4_HOLDING_ADDITIONAL_ZONE)
                ALL_HOLDING.extend(ALTHERMA_4_HOLDING_SELECT_ADDITIONAL_ZONE)

            sorted_list = sorted(ALL_HOLDING, key=lambda x: x[0])
            MAX_COUNT = 80
            decoded_values = await self._read_int16(
                self._unit.read_holding_registers, 0, MAX_COUNT
            )
        else:
            ALL_HOLDING = []
            ALL_HOLDING.extend(ALTHERMA_3_HOLDING)
            ALL_HOLDING.extend(ALTHERMA_3_HOLDING_SELECT)

            if self._additional_zone:
                ALL_HOLDING.extend(ALTHERMA_3_HOLDING_ADDITIONAL_ZONE)
                ALL_HOLDING.extend(ALTHERMA_3_HOLDING_SELECT_ADDITIONAL_ZONE)
            sorted_list = sorted(ALL_HOLDING, key=lambda x: x[0])

            decoded_values = await self._read_int16(
                self._unit.read_holding_registers, 0, 60
            )
            decoded_values.extend(
                await self._read_int16(self._unit.read_holding_registers, 60, 7)
            )

        # Iterate over the sorted list
        for register, _, key, fmt, *_ in sorted_list:
            self._store(data, unavailable, key, fmt, decoded_values[register - 1])

        if self.altherma_version != "Altherma 3 (EKRHH)":
            ALL_INPUT = []
            ALL_INPUT.extend(ALTHERMA_4_INPUT)
            ALL_INPUT.extend(ALTHERMA_4_INPUT_BINARY)
            if self._additional_zone:
                ALL_INPUT.extend(ALTHERMA_4_INPUT_ADDITIONAL_ZONE)
            sorted_list = sorted(ALL_INPUT, key=lambda x: x[0])
            decoded_values = await self._read_int16(
                self._unit.read_input_registers, 20, 67
            )
        else:
            ALL_INPUT = []
            ALL_INPUT.extend(ALTHERMA_3_INPUT)
            ALL_INPUT.extend(ALTHERMA_3_INPUT_BINARY)
            if self._additional_zone:
                ALL_INPUT.extend(ALTHERMA_3_INPUT_ADDITIONAL_ZONE)

            sorted_list = sorted(ALL_INPUT, key=lambda x: x[0])
            decoded_values = await self._read_int16(
                self._unit.read_input_registers, 20, 41
            )

        # Iterate over the sorted list
        for register, _, key, fmt, *_ in sorted_list:
            self._store(data, unavailable, key, fmt, decoded_values[register - 21])
        if self.altherma_version == "Altherma 3 (EKRHH)":
            data[FAULT_CODE_SENSOR[1]] = self._fault_code(data, "altherma3")
            return data
        data[FAULT_CODE_SENSOR[1]] = self._fault_code(data, "altherma4")

        ALL_COILS = []
        ALL_COILS.extend(ALTHERMA_4_COILS)
        if self._additional_zone:
            ALL_COILS.extend(ALTHERMA_4_COILS_ADDITIONAL_ZONE)

        sorted_list = sorted(ALL_COILS, key=lambda x: x[0])
        # Iterate over the sorted list
        decoded_values = await self._unit.read_coils(address=0, count=7)
        for item in sorted_list:
            offset = item[0] - 1
            data[item[2]] = decoded_values[offset]

        ALL_D_INPUTS = []
        ALL_D_INPUTS.extend(ALTHERMA_4_DISCRETE_INPUTS)
        
        if self._additional_zone:
            ALL_D_INPUTS.extend(ALTHERMA_4_DISCRETE_INPUTS_ADDITIONAL_ZONE )
        sorted_list = sorted(ALL_D_INPUTS, key=lambda x: x[0])    
        # Iterate over the sorted list
        decoded_values = await self._unit.read_discrete_inputs(address=0, count=26)
        for item in sorted_list:
            offset = item[0] - 1
            data[item[2]] = decoded_values[offset]
        return data
