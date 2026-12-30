"""Constants for the Nuvo Multi-Zone Amplifier integration."""

from homeassistant.const import Platform

DOMAIN = "nuvo"
PLATFORMS = [Platform.MEDIA_PLAYER]

# Configuration keys
CONF_ZONES = "zones"
CONF_SOURCES = "sources"

# Zone and source IDs (1-6 for E6G)
ZONE_IDS = [1, 2, 3, 4, 5, 6]
SOURCE_IDS = [1, 2, 3, 4, 5, 6]

# Services
SERVICE_SNAPSHOT = "snapshot"
SERVICE_RESTORE = "restore"

# Defaults; the GC-100's serial port 2 is TCP port 5000 (serial port 1 is 4999).
DEFAULT_PORT = 5000
DEFAULT_NAME = "Nuvo E6G"
