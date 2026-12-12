"""Unit tests for Flower Care → BTSensoren key mapping (no HA runtime)."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace


ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "custom_components" / "plantbot"


def _load_ble_bridge():
    """Load ble_bridge with stubbed Home Assistant deps."""
    # Stub packages so import of ble_bridge does not need a real HA install.
    for name in (
        "homeassistant",
        "homeassistant.config_entries",
        "homeassistant.core",
        "homeassistant.helpers",
        "homeassistant.helpers.device_registry",
        "homeassistant.helpers.entity_registry",
        "homeassistant.helpers.event",
        "aiomqtt",
        "aiomqtt.exceptions",
    ):
        if name not in sys.modules:
            sys.modules[name] = types.ModuleType(name)

    ha_cfg = sys.modules["homeassistant.config_entries"]
    ha_cfg.ConfigEntry = object

    ha_core = sys.modules["homeassistant.core"]
    ha_core.Event = object
    ha_core.HomeAssistant = object
    ha_core.callback = lambda f: f

    ha_dr = sys.modules["homeassistant.helpers.device_registry"]
    ha_dr.CONNECTION_BLUETOOTH = "bluetooth"
    ha_dr.DeviceEntry = object
    ha_dr.async_get = lambda hass: None

    ha_er = sys.modules["homeassistant.helpers.entity_registry"]
    ha_er.RegistryEntry = object
    ha_er.async_get = lambda hass: None
    ha_er.async_entries_for_device = lambda *a, **k: []

    ha_ev = sys.modules["homeassistant.helpers.event"]
    ha_ev.async_track_state_change_event = lambda *a, **k: None

    aiomqtt = sys.modules["aiomqtt"]
    aiomqtt.Client = object
    sys.modules["aiomqtt.exceptions"].MqttError = Exception

    # Minimal const module already in tree – load via package path
    if "custom_components" not in sys.modules:
        sys.modules["custom_components"] = types.ModuleType("custom_components")
    if "custom_components.plantbot" not in sys.modules:
        pkg = types.ModuleType("custom_components.plantbot")
        pkg.__path__ = [str(PKG)]
        sys.modules["custom_components.plantbot"] = pkg

    const_spec = importlib.util.spec_from_file_location(
        "custom_components.plantbot.const", PKG / "const.py"
    )
    const_mod = importlib.util.module_from_spec(const_spec)
    sys.modules["custom_components.plantbot.const"] = const_mod
    const_spec.loader.exec_module(const_mod)

    bridge_spec = importlib.util.spec_from_file_location(
        "custom_components.plantbot.ble_bridge", PKG / "ble_bridge.py"
    )
    bridge_mod = importlib.util.module_from_spec(bridge_spec)
    sys.modules["custom_components.plantbot.ble_bridge"] = bridge_mod
    bridge_spec.loader.exec_module(bridge_mod)
    return bridge_mod


def test_reading_key_from_unique_id_suffix():
    bridge = _load_ble_bridge()
    entry = SimpleNamespace(
        unique_id="5C:85:7E:14:D1:5F-moisture",
        original_device_class=None,
        device_class=None,
    )
    assert bridge._reading_key_for_entity(entry) == "hum"


def test_reading_key_from_device_class():
    bridge = _load_ble_bridge()
    entry = SimpleNamespace(
        unique_id="something-unknown",
        original_device_class="illuminance",
        device_class=None,
    )
    assert bridge._reading_key_for_entity(entry) == "light"


def test_mac_from_bluetooth_connection():
    bridge = _load_ble_bridge()
    device = SimpleNamespace(
        connections={("bluetooth", "5c:85:7e:14:d1:5f")},
        identifiers=set(),
    )
    assert bridge._mac_from_device(device) == "5C:85:7E:14:D1:5F"


def test_payload_shape_for_server():
    """Document expected MQTT body for plantbot-server BTSensoren parser."""
    mac = "5c:85:7e:14:d1:5f"
    payload = {
        "ip": "ha-ble",
        "body": {
            "name": "HA BLE Flower Care",
            "Sensoren": {
                "BTSensoren": {
                    mac: {
                        "temp": 20.8,
                        "hum": 5.0,
                        "bat": 100.0,
                        "con": 5.0,
                        "light": 117.0,
                        "time": 0,
                    }
                }
            },
        },
    }
    assert payload["ip"] == "ha-ble"
    assert "5c:85:7e:14:d1:5f" in payload["body"]["Sensoren"]["BTSensoren"]
    reading = payload["body"]["Sensoren"]["BTSensoren"][mac]
    assert set(reading) >= {"temp", "hum", "bat", "con", "light"}


if __name__ == "__main__":
    test_reading_key_from_unique_id_suffix()
    test_reading_key_from_device_class()
    test_mac_from_bluetooth_connection()
    test_payload_shape_for_server()
    print("OK")
