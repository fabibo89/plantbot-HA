# Changelog

Alle nennenswerten Änderungen an **PlantBot Bewässerung** (plantbot-HA) werden hier festgehalten.

## [1.2.10-zeta] – 2026-12-12

Siehe [`docs/releases/v1.2.10-zeta.md`](docs/releases/v1.2.10-zeta.md) (Änderungen seit **v1.2.10-epsilon**).

### Features

- HA BLE Flower Care Bridge (eigener Config-Eintrag) → MQTT `BTSensoren`
- Virtuelle Stationen (`is_virtual`): keine Bewässerungs-Hardware-Entities in HA
- Stabile Ventil-Entity-IDs `station_pN_vN`

### Fixes

- BT-Bodenfeuchtigkeit unter 5 % nicht mehr „unbekannt“

## [1.2.9-epsilon] – 2026-03-22

### Behoben / Robustheit

- **HTTP `/status`:** Längeres Timeout (15 s) für den Abruf der Station über `GET http://<IP>/status`, damit langsame Antworten der Firmware (WLAN, Last) seltener als Fehler enden. Der Wert steht zentral als `STATUS_REQUEST_TIMEOUT` in `coordinator.py`.

### Repository / Wartung

- **macOS:** `.DS_Store` aus dem Git-Index entfernt und dauerhaft über `.gitignore` ausgeschlossen (keine Finder-Metadaten mehr im Repo).

---

## [1.2.9-delta] und früher

Ältere Versionen sind vor diesem Changelog nicht dokumentiert; siehe Git-Tags und Commit-Historie.
