# Release notes

## Unreleased — Changes since 1.1.0

Heating-only Altherma 3 systems regain thermostat control, Altherma 4 gains two additional-zone schedule switches, and German translations are now available. You can also fine-tune heat output and COP calculations and connect multiple units through one Modbus gateway.

### Heating and hot water

- **Heating-only Altherma 3** ([#40](https://github.com/gerione/daikin-ha-ekrhh-modbus/issues/40)). When holding register 3 returns `32766` and input register 38 confirms heating, the main thermostat offers **Heat** and **Off**. You can adjust the target temperature and both zones’ heating offsets. The operation mode selector stays unavailable because the unit has a fixed mode. The integration skips writes to that register.
- **Altherma 4 schedules.** Enable the additional zone to get separate switches for its room heating and cooling schedules.
- **Auto mode.** The integration checks the heating and cooling targets against their individual limits before changing either setpoint, power or mode. In Auto, specify the low and high targets instead of a single temperature.
- **Domestic hot water.** The configured maximum temperature now applies to Altherma 4 reheat, boost and manual heat-up controls. It also continues to apply to Altherma 3 reheat. The upgrade leaves existing setpoints unchanged.

### Heat output and COP

Two new options are available for Altherma 3 and 4. Both preserve the previous calculation behavior by default.

| Option | Default | Effect |
| --- | --- | --- |
| Return water temperature correction | 0 K | Adds a correction of −5 to +5 K in 0.1 K steps before calculating ΔT, heat output and COP. The raw sensor reading stays unchanged. |
| Report heat output and COP only while the compressor runs | Off | When enabled, heat output and COP show as **Unknown** while the compressor is stopped and **Unavailable** if its status cannot be read. ΔT is still calculated independently. |

For example, if the return water sensor reads 0.9 K too high, enter **−0.9 K** as the correction.

### Setup and language

- **Multiple units per gateway.** Each combination of host, TCP port and Modbus unit address can be configured once. Units can share a display name without their devices or entities colliding.
- **Connection changes.** Editing an existing connection updates duplicate detection and preserves entity IDs. Setup and options validate the host, TCP port (1–65535) and polling interval (at least one second).
- **German translations.** Setup, options, help text, configuration errors and all 180 entity names now have German translations based on Daikin’s manuals. The heat pump model field also has a label in both English and German.

### Modbus reliability and diagnostics

- Home Assistant receives a complete set of readings after a successful poll. If the device rejects a register block, entities become unavailable until a poll succeeds. Partial readings no longer mix with older values.
- Climate and water heater entities clear stale temperatures and become unavailable when required operating states are missing.
- The integration recognizes `32766` alongside `32765` and `32767` as unavailable values while preserving the special meanings of the fault registers. Air2Air Smart Grid and power limit entities now use the same availability checks.
- Number entities keep the value reported by the heat pump after a write, including any adjustment made by the unit. Select entities match values by register code.
- Rejected number, select and switch commands now raise Home Assistant errors. Logs include the requested value and address, plus the raw device reply and decoded echo when available.

### Upgrading

- Existing entries migrate automatically. **Keep your existing entry** to preserve device and entity IDs. Missing or invalid polling intervals reset to 30 seconds.
- Review automations that write temperatures or switch operating modes. Out-of-range targets and rejected writes can now stop an automation unless it handles the error.

### Statistics repairs introduced in 1.1.0

Home Assistant may raise a “state class no longer available” repair for Unit error, Unit error sub code and Operation mode read. These sensors report status codes. The integration intentionally removed their measurement state class because averaging those codes has no physical meaning. Current states remain available. This change does not indicate a Modbus connection failure.
