DOMAIN = "plantbot"

# Fired when plantbot/{ip}/ack reports a finished watering job
# (job_id > 0 = Server-Job, job_id == 0 = HA Zeit/Volumen; Server- und Device-Modus).
EVENT_WATERING_FINISHED = "plantbot_watering_finished"

# Fired when plantbot/{ip}/alerts reports active/cleared station alerts.
EVENT_ALERT = "plantbot_alert"

ALERT_CODE_LABELS = {
    "water_level_low": "Wasserstand niedrig",
}

# HA Xiaomi BLE Flower Care → PlantBot MQTT bridge (options on server entry)
FLOWER_CARE_MODEL = "HHCCJCY01"
DEFAULT_BLE_BRIDGE_STATION_KEY = "ha-ble"
CONF_BLE_BRIDGE_ENABLED = "ble_bridge_enabled"
CONF_BLE_BRIDGE_STATION_KEY = "ble_bridge_station_key"
CONF_BLE_BRIDGE_DEVICES = "ble_bridge_devices"
# Options-Flow keys (same values; kept explicit for readability)
OPTION_BLE_BRIDGE_ENABLED = CONF_BLE_BRIDGE_ENABLED
OPTION_BLE_BRIDGE_STATION_KEY = CONF_BLE_BRIDGE_STATION_KEY
OPTION_BLE_BRIDGE_DEVICES = CONF_BLE_BRIDGE_DEVICES


def station_device_identifiers(station_id: str) -> set[tuple[str, str]]:
    """HA device identifiers for a station.

    Coordinator keys are already ``station_<id>``. Historically entities also
    used ``station_<key>`` (double prefix). Register both so old/new devices
    merge and Device-Triggers bind to the visible station device.
    """
    sid = str(station_id)
    return {(DOMAIN, sid), (DOMAIN, f"station_{sid}")}


def station_is_virtual(station: dict | None) -> bool:
    """True for virtual sensor-hub stations (no watering hardware)."""
    if not isinstance(station, dict):
        return False
    return bool(station.get("is_virtual"))

