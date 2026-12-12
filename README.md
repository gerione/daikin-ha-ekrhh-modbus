# Daikin EKRHH Modbus for Home Assistant
[![GitHub Release](https://img.shields.io/github/v/release/gerione/daikin-ha-ekrhh-modbus)](https://github.com/gerione/daikin-ha-ekrhh-modbus/releases)
[![License](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Daikin Modbus connects Home Assistant to a Daikin HomeHub over local Modbus TCP. On Altherma 3 and 4, you can control heating, cooling and domestic hot water, monitor temperatures and power, and track heat output and COP. Altherma 4 support is experimental. Air2Air units support Smart Grid mode and the demand control power limit.

See the [Daikin EKRHH installer guide](https://www.daikin.at/de_at/produktsuche/product.html/EKRHH.html#Installer-reference-guide-documents-b7f056ea11) for gateway settings and register tables.

## Installation
Use Home Assistant 2026.11.0 or newer for installation through HACS. Home Assistant's built-in Modbus integration manages the connection, so other integrations can share the gateway.

### HACS
1. Ensure [HACS](https://hacs.xyz/) is installed in your Home Assistant.
2. Search "Daikin Modbus"
3. Click **Install** and restart Home Assistant.

### Manually
Copy the `custom_components/daikin_ha_ekrhh_modbus` folder into your Home Assistant configuration directory under `custom_components`, then restart Home Assistant.

### Add a heat pump

1. Enable Modbus TCP on the gateway. For EKRHH, select use case 3 for Altherma or use case 4 for Air2Air. Note the host, TCP port and unit address.
2. Go to **Settings → Devices & services → Add integration** and search for **Daikin Modbus**.
3. Enter the connection details and select the heat pump model. For Altherma, match the zone and control settings to the unit.
4. Submit the form. Home Assistant checks the connection before adding the entry.

## Removal

To change the gateway address, use **Reconfigure** instead of deleting the entry.

1. Go to **Settings → Devices & services → Daikin Modbus**.
2. Find the entry for the heat pump you want to remove. Check any automations that use its entities.
3. Open that entry’s **⋮** menu, select **Delete**, and confirm.

This stops polling for that entry and removes its entities. The heat pump keeps its settings. Other entries and integrations can continue using the gateway.

To uninstall the integration files, first remove **all Daikin Modbus entries**. Then follow the instructions for your installation method and restart Home Assistant.

- **HACS:** Open Daikin Modbus in HACS and select **⋮ → Remove**.
- **Manual:** Remove only the `custom_components/daikin_ha_ekrhh_modbus` folder from your Home Assistant configuration directory.

## Connection and control settings

In **Settings → Devices & services → Daikin Modbus**, select the existing entry to make changes.

- Use **Reconfigure** in the entry menu to change the host, TCP port (1–65535), Modbus unit address (1–247) or heat pump model. Home Assistant checks the connection before saving. Changing the network address preserves the entry, device and entity IDs.
- Use **Options** to change the additional zone, climate control method, polling interval, power and hot water limits, return water correction or compressor setting. You can save preferences while the unit is offline. The polling interval must be at least one second.

Each combination of host, port and unit address can be configured once. Use different unit addresses for multiple units on one gateway. Use the same hostname or IP address consistently, since a hostname and its IP address are treated as different hosts.

Existing entries migrate automatically. You do not need to remove and re-add the integration.

The maximum domestic hot water temperature limits reheat on both Altherma models and also limits boost and manual heat-up on Altherma 4. It does not change the unit's existing setpoints. In Auto mode, both climate targets are checked against their own limits before either is written.

Enabling the additional zone on Altherma 4 also exposes its heating and cooling schedule switches. A rejected write raises a Home Assistant error so automations can handle the failure.

### Heating-only Altherma 3

Use the main zone climate entity to switch heating on or off and change the target temperature. The operation mode selector stays unavailable because the unit has a fixed mode. The integration detects this when holding register 3 returns `32766` and input register 38 reports heating. It then uses holding register 4 for power and leaves register 3 alone. Both zone offset controls use the heating setpoints.

### Heat output and COP

In the integration options, set **Return water temperature correction** to adjust the return temperature used for ΔT, heat output and COP. For example, enter `-0.9` K if the sensor reads 0.9 K too high. The raw temperature reading stays unchanged.

**Report heat output and COP only while the compressor runs** is off by default. Enable it on Altherma 3 or 4 to show heat output and COP as unknown while the compressor is stopped. If the compressor status itself is unavailable, both sensors become unavailable. ΔT remains independent of compressor status.

### Upgrade note for 1.1.0

Home Assistant may report “state class no longer available” for **Unit error**, **Unit error sub code** and **Operation mode read**. These values represent status codes, so version 1.1.0 intentionally stopped recording long-term measurement statistics for them. The sensors still report their current states. See the [release notes](CHANGELOG.md).

## Daikin Altherma 3 settings
### Working modes
EKRHH supports 3 modes. 
1. Use case 1 - PV self-consumption for Daikin Altherma
2. Use case 2 - PV self-consumption for Multi+(DHW)
3. Use case 3 - Modbus RTU/IP for Daikin Altherma
4. Use case 4 - Modbus TCP/IP or RTU for air-to-air heat pump
   
The integration only works with use case 3 and 4.

### Enabling Modbus TCP on Daikin Altherma 3
The following can be done in the ONECTA app:
▪ Add / remove the Daikin HomeHub to your home,
▪ Select a use case,
▪ Change the Modbus settings (for use case 3 and 4),

Modbus settings
Modbus protocol: RTU or TCP/IP (default)
In case of TCP/IP protocol, set the following:
▪ Encryption: none (default) or TLS (not tested)

You have to set it to TCP/IP for the integration to work. 

Select the right port at configuration: 
▪ No encryption: 502
▪ TLS encryption: 802

On the unit it is possible to set the smart grid setting via HomeHub (if desired).

## Integration quality

The [quality tracker](custom_components/daikin_ha_ekrhh_modbus/quality_scale.yaml) records our assessment against the [Home Assistant integration quality scale](https://contributors.home-assistant.io/core/quality-scale/rules/). Home Assistant classifies this integration as custom. The tracker records completed work, outstanding work and reasons for exemptions.

## Special thanks

Special thanks to [Solaredge Modbus](https://github.com/binsentsu/home-assistant-solaredge-modbus) and [Daikin Onecta](https://github.com/jwillemsen/daikin_onecta). 
A lot of this code is based off those repositories.
