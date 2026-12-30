# Nuvo Multi-Zone Amplifier

The `nuvo` integration allows you to control [Nuvo Essentia 6-Zone Amplifier](https://www.legrand.us/nuvo/audio-video/wired-audio-systems/nv-e6gm.aspx) using a serial connection via a [Global Caché](https://www.globalcache.com/) GC-100 or iTach IP2SL IP-to-RS232 gateway.

## Installation

This is a custom component and is not included in Home Assistant core. You must install it manually before you can configure it.

1. Copy the entire `nuvo` folder from this repository into your Home Assistant configuration directory:
   ```
   /config/custom_components/nuvo/
   ```

2. Restart Home Assistant to load the custom component

3. Once Home Assistant restarts, you can proceed with configuration (see below)

## Configuration

This integration is configured via the Home Assistant UI.

### Adding the Integration

1. Go to **Settings** > **Devices & Services**
2. Click **Add Integration**
3. Search for **Nuvo Multi-Zone Amplifier**
4. Enter the connection details:
   - **Name**: Friendly name for this integration (optional, defaults to "Nuvo E6G")
   - **Host**: IP address of the Global Caché gateway
   - **Port**: TCP port of the gateway's serial port the amplifier is connected to: 4999 for GC-100 serial port 1, 5000 for serial port 2 (default), 4999 for an iTach IP2SL
   - **Zones**: Names for each zone (1-6) you want to use
   - **Sources**: Names for each source (1-6) you want to use

### Configuration Options

- **host** (required): The IP address of the Global Caché gateway the Nuvo amplifier is connected to
- **port** (required): The TCP port of the gateway's serial port. The port must be set to 57600 baud, 8N1.
- **zones**: Names for zones 1-6. Each zone you configure will appear as a separate media player entity
- **sources**: Names for sources 1-6. Each source number corresponds to the input number on the Nuvo amplifier

### Modifying Configuration

You can modify zone and source names after setup:

1. Go to **Settings** > **Devices & Services**
2. Find the **Nuvo Multi-Zone Amplifier** integration
3. Click **Configure**
4. Update zone and source names as needed

The host and port can be changed with **Reconfigure**.

## Entities and actions

Each configured zone is a media player with power, source, volume and mute.
The zones are polled every 30 seconds, one after the other, and update right
away after a command.

- `nuvo.snapshot` saves the state of the targeted zones, and `nuvo.restore`
  restores it (power, source, volume and mute).

## GC-100 notes

Each GC-100 serial port accepts a single TCP connection and passes one command
at a time. The integration keeps one persistent connection for all zones, sends
one command at a time with the 50 ms gap the amplifier needs, wakes it from
standby before each command, and reconnects if the gateway drops the
connection. Do not point anything else at the same port while the integration
is loaded.

`gc100.py` is shared verbatim with the `benq` integration.

## YAML

YAML configuration is no longer supported, nor imported. Entries imported from
YAML by earlier versions keep working; remove any `nuvo` entries from
`configuration.yaml`.
