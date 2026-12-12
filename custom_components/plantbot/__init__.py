import logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from .const import DOMAIN, station_device_identifiers, station_is_virtual
from .coordinator import PlantbotHACoordinator
from .valve import ENTITIES

import asyncio

PLATFORMS = ["valve", "sensor", "update", "button"]
_LOGGER = logging.getLogger(__name__)


def _async_register_station_devices(
    hass: HomeAssistant, entry: ConfigEntry, coordinator: PlantbotHACoordinator
) -> None:
    """Geräte explizit an Config-Entry hängen – sonst lädt HA kein plantbot.device_trigger."""
    registry = dr.async_get(hass)
    stations = coordinator.data or {}
    if not stations:
        _LOGGER.warning(
            "Keine Stationen für Device-Registrierung (Entry %s) – "
            "Device-Trigger erscheinen ggf. erst nach Reload",
            entry.entry_id,
        )
        return

    for station_id, station in stations.items():
        if not isinstance(station, dict):
            continue
        identifiers = station_device_identifiers(station_id)
        kwargs = {
            "config_entry_id": entry.entry_id,
            "identifiers": identifiers,
            "manufacturer": "PlantBot",
            "model": (
                "Virtuelle Station"
                if station_is_virtual(station)
                else "Bewässerungsstation"
            ),
            "name": station.get("name") or f"Station {station_id}",
        }
        ip = station.get("ip")
        if ip:
            kwargs["configuration_url"] = f"http://{ip}"
        device = registry.async_get_or_create(**kwargs)
        _LOGGER.info(
            "PlantBot-Gerät registriert: name=%s id=%s identifiers=%s config_entry=%s",
            device.name,
            device.id,
            identifiers,
            getattr(device, "config_entry_id", None),
        )

async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Set up PlantBot HA from a config entry."""
    try:
        _LOGGER.info("Starte Setup für PlantBot HA Integration, Entry ID: %s", entry.entry_id)

        # Validiere Config-Daten
        if not entry.data:
            _LOGGER.error("Keine Config-Daten in Entry gefunden")
            return False

        config_data = entry.data
        connection_type = config_data.get("connection_type")

        if not connection_type:
            _LOGGER.error("Kein connection_type in Config-Daten gefunden")
            return False

        # Dedicated HA BLE Bridge entry: only MQTT publish, no station platforms
        if connection_type == "ble_bridge":
            return await _async_setup_ble_bridge_entry(hass, entry)

        if connection_type == "server":
            if not config_data.get("server_url"):
                _LOGGER.error("Kein server_url in Config-Daten gefunden")
                return False
        elif connection_type == "device":
            if not config_data.get("device_ip"):
                _LOGGER.error("Kein device_ip in Config-Daten gefunden")
                return False
        else:
            _LOGGER.error("Ungültiger connection_type: %s", connection_type)
            return False

        _LOGGER.debug("Config-Daten validiert: connection_type=%s", connection_type)

        coordinator = PlantbotHACoordinator(hass, config_data, entry.entry_id)
        _LOGGER.debug("Coordinator erstellt, starte ersten Refresh")

        # Speichere Coordinator zuerst, damit Platforms darauf zugreifen können
        hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
            "coordinator": coordinator,
            "ble_bridge": None,
        }
        _LOGGER.debug("Coordinator zu hass.data hinzugefügt")

        # Starte ersten Refresh mit Timeout, aber blockiere nicht das Setup
        try:
            await asyncio.wait_for(coordinator.async_config_entry_first_refresh(), timeout=30.0)
            _LOGGER.debug("Erster Refresh erfolgreich")
        except asyncio.TimeoutError:
            _LOGGER.warning("Timeout beim ersten Refresh (wird bei nächstem Update erneut versucht)")
            # Erstelle trotzdem einen Eintrag, damit die Integration geladen wird
        except asyncio.CancelledError:
            _LOGGER.warning("Erster Refresh abgebrochen (wird bei nächstem Update erneut versucht)")
        except Exception as refresh_error:
            _LOGGER.warning("Fehler beim ersten Refresh (wird bei nächstem Update erneut versucht): %s", refresh_error)
            # Erstelle trotzdem einen Eintrag, damit die Integration geladen wird
            # Der Coordinator wird bei den nächsten Updates versuchen, die Daten zu holen

        # Lade Platforms - auch wenn Refresh fehlgeschlagen ist
        # async_forward_entry_setups kümmert sich um fehlerhafte Platforms
        try:
            await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
            _LOGGER.info("Platforms erfolgreich geladen: %s", PLATFORMS)
        except asyncio.CancelledError:
            _LOGGER.error("Platform-Setup wurde abgebrochen")
            raise
        except Exception as platform_error:
            _LOGGER.error("Fehler beim Laden der Platforms: %s", platform_error, exc_info=True)
            raise
        _LOGGER.debug("Platforms geladen")

        # Nach Platforms: Geräte an Config-Entry binden (für Device-Trigger)
        _async_register_station_devices(hass, entry, coordinator)

        # device_trigger lazy-loadet HA sonst still – Importfehler hier sichtbar machen
        try:
            from . import device_trigger as _device_trigger  # noqa: F401

            _LOGGER.info("device_trigger-Modul Import OK")
        except Exception:
            _LOGGER.exception(
                "device_trigger-Modul Import FEHLGESCHLAGEN – "
                "Automation-Geräte-Trigger erscheinen nicht"
            )

        # Legacy: Bridge als Option am Server-Eintrag (nur wenn kein eigener Bridge-Eintrag)
        if connection_type == "server" and not _has_dedicated_ble_bridge(hass):
            from .ble_bridge import FlowerCareBleBridge

            bridge = FlowerCareBleBridge(hass, entry, coordinator)
            hass.data[DOMAIN][entry.entry_id]["ble_bridge"] = bridge
            await bridge.async_start()
            entry.async_on_unload(entry.add_update_listener(_async_update_listener))

        # Registriere Services für Ventilsteuerung
        # Die services.yaml wird automatisch von Home Assistant geladen
        hass.services.async_register(DOMAIN, "open_for_seconds", handle_open_for_seconds)
        hass.services.async_register(DOMAIN, "open_for_volume", handle_open_for_volume)
        _LOGGER.info("PlantBot HA Integration erfolgreich geladen")

        return True
    except Exception as e:
        _LOGGER.exception("Kritischer Fehler beim Laden der PlantBot HA Integration: %s", e)
        return False


def _has_dedicated_ble_bridge(hass: HomeAssistant) -> bool:
    for e in hass.config_entries.async_entries(DOMAIN):
        if e.data.get("connection_type") == "ble_bridge":
            return True
    return False


async def _async_setup_ble_bridge_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Setup for connection_type=ble_bridge (Flower Care → MQTT only)."""
    from .ble_bridge import BleBridgeMqttHost, FlowerCareBleBridge
    from .const import OPTION_BLE_BRIDGE_ENABLED

    if not entry.data.get("mqtt_broker"):
        _LOGGER.error("HA BLE Bridge: kein MQTT-Broker (Server-Eintrag nötig)")
        return False

    # Avoid double-publish: turn off legacy bridge options on server entries
    for other in hass.config_entries.async_entries(DOMAIN):
        if other.entry_id == entry.entry_id:
            continue
        if other.data.get("connection_type") != "server":
            continue
        if not (other.options or {}).get(OPTION_BLE_BRIDGE_ENABLED):
            continue
        new_opts = dict(other.options or {})
        new_opts[OPTION_BLE_BRIDGE_ENABLED] = False
        hass.config_entries.async_update_entry(other, options=new_opts)
        runtime = _entry_runtime(hass, other.entry_id)
        if runtime and runtime.get("ble_bridge"):
            await runtime["ble_bridge"].async_stop()

    mqtt_host = BleBridgeMqttHost(dict(entry.data))
    bridge = FlowerCareBleBridge(hass, entry, mqtt_host)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = {
        "coordinator": None,
        "ble_bridge": bridge,
    }
    await bridge.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _LOGGER.info("HA BLE Bridge Entry geladen: %s", entry.title)
    return True


def _entry_runtime(hass: HomeAssistant, entry_id: str):
    """Return coordinator (legacy) or runtime dict for an entry."""
    data = hass.data.get(DOMAIN, {}).get(entry_id)
    if isinstance(data, dict) and "coordinator" in data:
        return data
    # Legacy: entry stored coordinator directly
    if data is not None:
        return {"coordinator": data, "ble_bridge": None}
    return None


def get_coordinator(hass: HomeAssistant, entry_id: str):
    """Return the PlantbotHACoordinator for a config entry."""
    runtime = _entry_runtime(hass, entry_id)
    return runtime["coordinator"] if runtime else None


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload BLE bridge when options change."""
    runtime = _entry_runtime(hass, entry.entry_id)
    if not runtime:
        return
    bridge = runtime.get("ble_bridge")
    conn = entry.data.get("connection_type")
    if bridge is None and conn == "ble_bridge":
        from .ble_bridge import BleBridgeMqttHost, FlowerCareBleBridge

        bridge = FlowerCareBleBridge(hass, entry, BleBridgeMqttHost(dict(entry.data)))
        runtime["ble_bridge"] = bridge
        hass.data[DOMAIN][entry.entry_id] = runtime
    elif bridge is None and conn == "server" and runtime.get("coordinator"):
        if _has_dedicated_ble_bridge(hass):
            return
        from .ble_bridge import FlowerCareBleBridge

        bridge = FlowerCareBleBridge(hass, entry, runtime["coordinator"])
        runtime["ble_bridge"] = bridge
        hass.data[DOMAIN][entry.entry_id] = runtime
    if bridge:
        await bridge.async_start()


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Unload a config entry."""
    if entry.data.get("connection_type") == "ble_bridge":
        runtime = _entry_runtime(hass, entry.entry_id)
        if runtime and runtime.get("ble_bridge"):
            await runtime["ble_bridge"].async_stop()
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
        return True

    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        runtime = _entry_runtime(hass, entry.entry_id)
        if runtime:
            bridge = runtime.get("ble_bridge")
            if bridge:
                await bridge.async_stop()
            coordinator = runtime.get("coordinator")
            if coordinator:
                # Stoppe MQTT-Subscribe
                if coordinator._mqtt_subscribe_task:
                    coordinator._mqtt_subscribe_task.cancel()
                    try:
                        await coordinator._mqtt_subscribe_task
                    except asyncio.CancelledError:
                        pass
                if coordinator._mqtt_subscribe_client:
                    try:
                        await coordinator._mqtt_subscribe_client.disconnect()
                    except Exception:
                        pass
        hass.data[DOMAIN].pop(entry.entry_id, None)
    return unload_ok

async def handle_open_for_seconds(call):
    """Service-Handler: Öffne Ventil für eine bestimmte Dauer."""
    valve_id = call.data.get("valve")
    duration = call.data.get("duration")
    
    if not valve_id or not duration:
        _LOGGER.error("valve und duration müssen angegeben werden")
        return
    
    entity = ENTITIES.get(valve_id)
    if entity:
        _LOGGER.debug("Komponente gefunden %s", entity.valve_id)
        await entity.open_for_seconds(duration)
    else:
        _LOGGER.error("Komponente nicht gefunden %s", valve_id)

async def handle_open_for_volume(call):
    """Service-Handler: Öffne Ventil für ein bestimmtes Volumen."""
    valve_id = call.data.get("valve")
    volume = call.data.get("volume")
    
    if not valve_id or not volume:
        _LOGGER.error("valve und volume müssen angegeben werden")
        return
    
    entity = ENTITIES.get(valve_id)
    if entity:
        _LOGGER.debug("Komponente gefunden %s", entity.valve_id)
        await entity.open_for_volume(volume)
    else:
        _LOGGER.error("Komponente nicht gefunden %s", valve_id)

