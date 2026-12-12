# Release notes

## Unreleased

- Heating-only Altherma 3 systems can use the main thermostat and zone offsets even when the operation mode selector is unavailable. The thermostat offers Heat and Off and avoids writes to the fixed mode register.
- A new option limits heat output and COP readings to periods when the compressor runs. It is disabled by default and leaves ΔT unchanged.
- The return water temperature correction adjusts ΔT, heat output and COP without changing the raw sensor reading.

## 1.1.0 upgrade note

Home Assistant may raise a “state class no longer available” repair for Unit error, Unit error sub code and Operation mode read. These sensors report status codes. The integration intentionally removed their measurement state class because averaging those codes has no physical meaning. Current states remain available. This change does not indicate a Modbus connection failure.
