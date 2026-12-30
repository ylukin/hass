# BenQ Projector (RS-232 via GC-100)

Controls a BenQ projector over its RS-232 port, through a serial port of a
[Global Caché GC-100](https://www.globalcache.com/) or iTach IP2SL gateway.
Unlike the infrared-only core `benq_projector_infrared` integration, the
projector's state is read back over the serial link, so nothing is assumed.

Written for and tested against the protocol of the **W1080ST**; other BenQ
models that use the same `*item=value#` RS-232 protocol should work, and
settings a model does not support become unavailable.

## Installation

1. Copy the `benq` folder to `/config/custom_components/benq/`.
2. Restart Home Assistant.
3. **Settings** > **Devices & services** > **Add integration** > **BenQ Projector (RS-232 via GC-100)**.
4. Enter the gateway's host, and the TCP port of the serial port the projector
   is connected to: **4999** for serial port 1, **5000** for serial port 2.

The host and port can be changed later with **Reconfigure**.

### Serial settings

The projector and the gateway's serial port must use the same baud rate, 8N1.
The GC-100 supports up to 57600 baud, while BenQ projectors usually default to
115200: set the projector's baud rate in its menu (W1080ST: *System Setup:
Advanced* > *Baud Rate*) to one the gateway supports, and set the gateway's
port to match on its web page.

## Entities

| Entity | Notes |
| --- | --- |
| Media player | Power, input (HDMI 1, HDMI 2, PC, Component, Video, S-Video), speaker mute and volume (0–10). |
| Picture mode select | Dynamic, Standard, Cinema, User 1, User 2. Shows unknown for modes it cannot set (User 3, 3D, ISF). |
| Lamp mode select | Normal, Economic, SmartEco. |
| Aspect ratio select | Auto, Real, 4:3, Wide, Anamorphic, Letterbox. |
| Color temperature select | Warm, Normal, Cool. Shows unknown for Lamp Native. |
| BrilliantColor switch | |
| Lamp hours sensor | Diagnostic; also read while the projector is off. |

The projector only answers power queries in standby, so the selects and the
switch are unavailable while it is off. The state is polled every 30 seconds.

## Behavior

* **Power off** sends the off command twice, a second apart, as the remote
  needs; over RS-232 the second one is harmless.
* **Warming up and cooling down**: the projector refuses commands for a minute
  or two after being turned on or off. A refused command raises an error that
  says why, and polling keeps the last known state until it settles.

## GC-100 notes

Each GC-100 serial port accepts a single TCP connection and passes one command
at a time. The integration keeps one persistent connection per projector, sends
one command at a time, and reconnects if the gateway drops the connection. Do
not point anything else (another integration, a test with `nc`) at the same
port while the integration is loaded. The projector and the Nuvo amplifier are
on separate serial ports, so separate TCP ports, and do not interfere.

`gc100.py` is shared verbatim with the `nuvo` integration.

## Not implemented

The RS-232 protocol has more that could be added if useful: blank and freeze,
OSD menu navigation keys, 3D sync settings, keystone, and setup settings such as
the projector's position.
