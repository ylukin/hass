"""Constants for the HAI Omni integration."""

from datetime import timedelta

from homeassistant.const import Platform

DOMAIN = "hai"

PLATFORMS = [Platform.BINARY_SENSOR, Platform.LIGHT, Platform.SENSOR, Platform.SWITCH]

DEFAULT_SCAN_INTERVAL = timedelta(seconds=30)
REQUEST_TIMEOUT = 15
# hai-proxy runs one `hai` process per request; keep the panel link from being flooded.
MAX_CONCURRENT_REQUESTS = 2

SUBENTRY_TYPE_UNIT = "unit"
SUBENTRY_TYPE_ZONE = "zone"
SUBENTRY_TYPE_SENSOR = "sensor"

CONF_UNIT_ID = "unit_id"
CONF_UNIT_TYPE = "unit_type"
CONF_ZONE_ID = "zone_id"
CONF_SENSOR_TYPE = "sensor_type"

UNIT_TYPE_DIMMER = "dimmer"
UNIT_TYPE_LIGHT = "light"
UNIT_TYPE_SWITCH = "switch"
UNIT_TYPES = [UNIT_TYPE_DIMMER, UNIT_TYPE_LIGHT, UNIT_TYPE_SWITCH]

# What a temperature-reporting zone measures. Omni humidity sensors report in
# the temperature format, with 0-100 F meaning 0-100 % relative humidity.
SENSOR_TYPE_TEMPERATURE = "temperature"
SENSOR_TYPE_HUMIDITY = "humidity"
SENSOR_TYPES = [SENSOR_TYPE_TEMPERATURE, SENSOR_TYPE_HUMIDITY]

# Omni unit status codes, see omni_protocol.h in hai-omni-communication-library.
UNIT_STATUS_OFF = 0
UNIT_STATUS_ON = 1
UNIT_STATUS_LEVEL_0 = 100
UNIT_STATUS_LEVEL_100 = 200

ZONE_STATUS_SECURE = "Secure"
ZONE_STATUS_NOT_READY = "Not ready"

MIN_ID = 1
MAX_ID = 511
