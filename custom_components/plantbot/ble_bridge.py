"""Bridge Xiaomi BLE Flower Care (HHCCJCY01) sensors into PlantBot MQTT format."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

from aiomqtt import Client as MQTTClient
from aiomqtt.exceptions import MqttError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_BLE_BRIDGE_DEVICES,
    CONF_BLE_BRIDGE_ENABLED,
    CONF_BLE_BRIDGE_STATION_KEY,
    DEFAULT_BLE_BRIDGE_STATION_KEY,
    FLOWER_CARE_MODEL,
    OPTION_BLE_BRIDGE_DEVICES,
    OPTION_BLE_BRIDGE_ENABLED,
    OPTION_BLE_BRIDGE_STATION_KEY,
)

_LOGGER = logging.getLogger(__name__)

# Xiaomi BLE unique_id suffix → PlantBot BTSensoren key
_UNIQUE_SUFFIX_TO_KEY = {
    "temperature": "temp",
    "moisture": "hum",
    "conductivity": "con",
    "illuminance": "light",
    "battery": "bat",
}

_DEVICE_CLASS_TO_KEY = {
    "temperature": "temp",
    "moisture": "hum",
    "humidity": "hum",  # rare alias
    "conductivity": "con",
    "illuminance": "light",
    "battery": "bat",
}

_PUBLISH_DEBOUNCE_S = 1.5


def list_flower_care_devices(hass: HomeAssistant) -> dict[str, str]:
    """Return {device_id: label} for Xiaomi Flower Care devices."""
    registry = dr.async_get(hass)
    choices: dict[str, str] = {}
    for device in registry.devices.values():
        if (device.model or "").upper() != FLOWER_CARE_MODEL:
            continue
        label = device.name_by_user or device.name or device.id
        mac = _mac_from_device(device)
        if mac:
            label = f"{label} ({mac})"
        choices[device.id] = label
    return dict(sorted(choices.items(), key=lambda item: item[1].lower()))


def _mac_from_device(device: dr.DeviceEntry) -> str | None:
    for conn_type, value in device.connections:
        if conn_type == dr.CONNECTION_BLUETOOTH and value:
            return str(value).upper()
    for id_domain, value in device.identifiers:
        if id_domain == "bluetooth" and value and ":" in str(value):
            return str(value).upper()
    return None


def _reading_key_for_entity(entry: er.RegistryEntry) -> str | None:
    unique_id = (entry.unique_id or "").lower()
    for suffix, key in _UNIQUE_SUFFIX_TO_KEY.items():
        if unique_id.endswith(f"-{suffix}"):
            return key
    device_class = (entry.original_device_class or entry.device_class or "").lower()
    return _DEVICE_CLASS_TO_KEY.get(device_class)


def _bridge_options(entry: ConfigEntry) -> dict[str, Any]:
    """Merge options with data keys (dedicated ble_bridge entry is always on)."""
    options = dict(entry.options or {})
    data = entry.data or {}
    is_dedicated = data.get("connection_type") == "ble_bridge"
    enabled_default = True if is_dedicated else data.get(CONF_BLE_BRIDGE_ENABLED, False)
    return {
        CONF_BLE_BRIDGE_ENABLED: options.get(
            OPTION_BLE_BRIDGE_ENABLED,
            enabled_default,
        ),
        CONF_BLE_BRIDGE_STATION_KEY: (
            options.get(OPTION_BLE_BRIDGE_STATION_KEY)
            or data.get(CONF_BLE_BRIDGE_STATION_KEY)
            or DEFAULT_BLE_BRIDGE_STATION_KEY
        ),
        CONF_BLE_BRIDGE_DEVICES: list(
            options.get(
                OPTION_BLE_BRIDGE_DEVICES,
                data.get(CONF_BLE_BRIDGE_DEVICES, []),
            )
            or []
        ),
    }


class BleBridgeMqttHost:
    """Minimal MQTT host for dedicated ble_bridge config entries."""

    def __init__(self, config_data: dict[str, Any]) -> None:
        self.mqtt_broker = config_data.get("mqtt_broker")
        self.mqtt_port = int(config_data.get("mqtt_port") or 1883)
        self.mqtt_username = config_data.get("mqtt_username")
        self.mqtt_password = config_data.get("mqtt_password")

    def _get_mqtt_client_config(self, client_id: str) -> dict[str, Any]:
        client_kwargs: dict[str, Any] = {
            "hostname": self.mqtt_broker,
            "port": self.mqtt_port,
            "identifier": client_id,
        }
        if self.mqtt_username:
            client_kwargs["username"] = self.mqtt_username
        if self.mqtt_password:
            client_kwargs["password"] = self.mqtt_password
        return client_kwargs


class FlowerCareBleBridge:
    """Publish selected Flower Care device states as plantbot/.../sensors MQTT."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, coordinator) -> None:
        self.hass = hass
        self.entry = entry
        self.coordinator = coordinator
        self._unsub_state = None
        self._debounce_handle: asyncio.TimerHandle | None = None
        self._started = False

    @property
    def enabled(self) -> bool:
        opts = _bridge_options(self.entry)
        return bool(opts[CONF_BLE_BRIDGE_ENABLED] and opts[CONF_BLE_BRIDGE_DEVICES])

    async def async_start(self) -> None:
        if self._started:
            await self.async_stop()
        self._started = True
        if not self.enabled:
            _LOGGER.info("HA BLE Bridge deaktiviert oder keine Geräte gewählt")
            return
        entity_ids = self._tracked_entity_ids()
        if not entity_ids:
            _LOGGER.warning(
                "HA BLE Bridge aktiv, aber keine Flower-Care-Entities gefunden"
            )
            return
        self._unsub_state = async_track_state_change_event(
            self.hass, entity_ids, self._async_state_changed
        )
        _LOGGER.info(
            "HA BLE Bridge aktiv: %d Entities → plantbot/%s/sensors",
            len(entity_ids),
            _bridge_options(self.entry)[CONF_BLE_BRIDGE_STATION_KEY],
        )
        # Initial snapshot
        self.hass.async_create_task(self.async_publish_now())

    async def async_stop(self) -> None:
        if self._debounce_handle:
            self._debounce_handle.cancel()
            self._debounce_handle = None
        if self._unsub_state:
            self._unsub_state()
            self._unsub_state = None
        self._started = False

    def _tracked_entity_ids(self) -> list[str]:
        opts = _bridge_options(self.entry)
        device_ids = set(opts[CONF_BLE_BRIDGE_DEVICES])
        ent_reg = er.async_get(self.hass)
        entity_ids: list[str] = []
        for entry in ent_reg.entities.values():
            if entry.device_id not in device_ids:
                continue
            if entry.domain != "sensor" or entry.disabled:
                continue
            if _reading_key_for_entity(entry) is None:
                continue
            entity_ids.append(entry.entity_id)
        return entity_ids

    @callback
    def _async_state_changed(self, event: Event) -> None:
        if self._debounce_handle:
            self._debounce_handle.cancel()
        loop = self.hass.loop
        self._debounce_handle = loop.call_later(
            _PUBLISH_DEBOUNCE_S,
            lambda: self.hass.async_create_task(self.async_publish_now()),
        )

    def _build_btsensoren(self) -> dict[str, dict[str, Any]]:
        opts = _bridge_options(self.entry)
        device_ids = set(opts[CONF_BLE_BRIDGE_DEVICES])
        dev_reg = dr.async_get(self.hass)
        ent_reg = er.async_get(self.hass)
        by_mac: dict[str, dict[str, Any]] = {}

        for device_id in device_ids:
            device = dev_reg.async_get(device_id)
            if not device:
                continue
            mac = _mac_from_device(device)
            if not mac:
                _LOGGER.warning("Flower Care Gerät %s ohne Bluetooth-MAC", device_id)
                continue
            mac_key = mac.lower()
            readings: dict[str, Any] = {"time": 0}
            for entry in er.async_entries_for_device(ent_reg, device_id):
                if entry.domain != "sensor" or entry.disabled:
                    continue
                key = _reading_key_for_entity(entry)
                if not key:
                    continue
                state = self.hass.states.get(entry.entity_id)
                if state is None or state.state in ("unknown", "unavailable"):
                    continue
                try:
                    readings[key] = float(state.state)
                except (TypeError, ValueError):
                    continue
            # Only publish if we have at least one measurement besides time
            if len(readings) > 1:
                by_mac[mac_key] = readings
        return by_mac

    async def async_publish_now(self) -> bool:
        if not self.coordinator.mqtt_broker:
            _LOGGER.error("HA BLE Bridge: kein MQTT-Broker konfiguriert")
            return False
        opts = _bridge_options(self.entry)
        station_key = str(opts[CONF_BLE_BRIDGE_STATION_KEY]).strip() or DEFAULT_BLE_BRIDGE_STATION_KEY
        btsensoren = self._build_btsensoren()
        if not btsensoren:
            _LOGGER.debug("HA BLE Bridge: keine gültigen Messwerte zum Publish")
            return False

        payload = {
            "ip": station_key,
            "body": {
                "name": "HA BLE Flower Care",
                "Sensoren": {"BTSensoren": btsensoren},
            },
        }
        topic = f"plantbot/{station_key}/sensors"
        payload_json = json.dumps(payload)
        client_id = f"plantbot_ble_{self.entry.entry_id}_{int(time.time()) % 100000}"
        client_kwargs = self.coordinator._get_mqtt_client_config(client_id)
        try:
            async with MQTTClient(**client_kwargs) as client:
                await client.publish(topic, payload_json, qos=1, retain=True)
            _LOGGER.info(
                "HA BLE Bridge published %d Flower Care → %s",
                len(btsensoren),
                topic,
            )
            return True
        except MqttError as err:
            _LOGGER.error("HA BLE Bridge MQTT-Fehler: %s", err)
            return False
        except Exception as err:  # noqa: BLE001
            _LOGGER.exception("HA BLE Bridge Publish fehlgeschlagen: %s", err)
            return False
