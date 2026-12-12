# Changelog

Alle nennenswerten Änderungen an **PlantBot Bewässerung** (plantbot-HA) werden hier festgehalten.

## [1.2.13] – 2026-12-12

### Verhalten

- **Virtuelle Stationen:** Server-Flag `is_virtual` → in HA keine Pumpen/Ventile/Flow/Bewässerung/Firmware/Buttons, nur Status + BT/Modbus-Sensoren.

## [1.2.12] – 2026-12-12

### Neu

- **Eintrag hinzufügen → HA BLE Flower Care Bridge:** eigener Config-Eintrag mit Sensor-Auswahl (MQTT vom Server-Eintrag).

## [1.2.11] – 2026-12-12

### Neu

- **HA BLE Flower Care Bridge:** Xiaomi Flower Care (`HHCCJCY01`) → MQTT `plantbot/{station_key}/sensors` im nativen `BTSensoren`-Format.
- Options am Server-Eintrag: Bridge an/aus, Station-Key (Standard `ha-ble`), Geräte-Multi-Select.

## [1.2.9-epsilon] – 2026-03-22

### Behoben / Robustheit

- **HTTP `/status`:** Längeres Timeout (15 s) für den Abruf der Station über `GET http://<IP>/status`, damit langsame Antworten der Firmware (WLAN, Last) seltener als Fehler enden. Der Wert steht zentral als `STATUS_REQUEST_TIMEOUT` in `coordinator.py`.

### Repository / Wartung

- **macOS:** `.DS_Store` aus dem Git-Index entfernt und dauerhaft über `.gitignore` ausgeschlossen (keine Finder-Metadaten mehr im Repo).

---

## [1.2.9-delta] und früher

Ältere Versionen sind vor diesem Changelog nicht dokumentiert; siehe Git-Tags und Commit-Historie.
