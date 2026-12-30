"""Constants for the BenQ projector (RS-232 via GC-100) integration."""

from datetime import timedelta
from enum import StrEnum

from homeassistant.const import Platform

DOMAIN = "benq"
PLATFORMS = [Platform.MEDIA_PLAYER, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]

DEFAULT_NAME = "BenQ projector"
# GC-100 serial port 1; serial port 2 is 5000.
DEFAULT_PORT = 4999

SCAN_INTERVAL = timedelta(seconds=30)

# The projector only powers off when the off command is confirmed by a second one
# (as with the remote); over RS-232 the second one is harmless if not needed.
POWER_OFF_CONFIRM_DELAY = 1.0

# How long after a power command a "Block item" reply is put down to the
# projector warming up or cooling down (W1080ST manual: about 90 s cool-down).
WARM_UP_TIME = timedelta(seconds=60)
COOL_DOWN_TIME = timedelta(seconds=120)

# Volume range of the projector's speaker.
VOLUME_MAX = 10


class BenQBusyReason(StrEnum):
    """Why the projector refuses commands."""

    WARMING_UP = "warming_up"
    COOLING_DOWN = "cooling_down"
    BUSY = "busy"
