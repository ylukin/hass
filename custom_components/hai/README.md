
# HAI Omni

The `hai` integration controls an [HAI (Leviton) Omni home automation system](https://www.leviton.com/en/products/20a00-2) through [hai-proxy](https://github.com/ylukin/hai-proxy).

- Omni **units** become lights (dimmable or on/off) or switches.
- Omni **zones** become binary sensors (door, window, motion, and so on).

Each unit and zone gets a unique ID and its own device, so names, areas, icons and entity IDs can be managed from the UI.

## Setup

1. Copy `custom_components/hai` into your Home Assistant `config/custom_components/` folder and restart.
2. Go to **Settings > Devices & services > Add integration > HAI Omni**.
3. Enter the hai-proxy host and API key (one of the tokens in the hai-proxy token file). A bare host name such as `hai.mydomain.com` means `https://hai.mydomain.com`; a full URL such as `http://hai-proxy:7881` is also accepted, but use plain http only on a private network such as a Docker network, since the API key is sent with every request.
4. On the integration page, use **Add unit** and **Add zone** for each unit and zone. Leave the name empty to use the name stored in the Omni panel. Unit and zone numbers are the ones programmed in the panel.

Use the ⋮ menu next to a unit or zone to rename it or change its type or device class. Use **Reconfigure** on the integration to change the hai-proxy host or API key.

If hai-proxy rejects the API key, or none is configured yet (an entry created before hai-proxy required one, or imported from YAML), Home Assistant shows a re-authentication prompt asking for the key.

## Migrating from YAML

Earlier versions were set up in `configuration.yaml` (`light:`, `switch:` and `binary_sensor:` entries with `platform: hai`). On the first start with this version, that configuration is imported automatically:

- one config entry is created per hai-proxy host;
- every device and zone becomes a unit or zone in it, with the same name, so entity IDs such as `light.kitchen_recessed` do not change;
- a repair issue asks you to remove the `platform: hai` entries from `configuration.yaml`, then restart.

Once imported, the YAML is no longer used. A unit or zone you delete in the UI is imported again on the next restart if it is still in YAML.

## Behavior

- All units and zones are polled every 30 seconds, at most two hai-proxy requests at a time.
- A unit or zone that hai-proxy cannot read shows as unavailable; the others keep working.
- A zone reports on when it is *Not ready* and off when *Secure*. A zone in *Trouble* is unknown.
- Brightness 1–255 maps to Omni levels 1–100%. Turning a dimmer on without a brightness sends the Omni `on` command (full level).
