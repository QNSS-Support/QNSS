# QNSS — GNSS Surveying for QGIS

QNSS is a dockable QGIS plugin for GNSS point measurements and stakeout. It reads NMEA data from a receiver, displays the live position and quality information, and stores measurements in a GeoPackage.

**Languages:** German and English  
**QGIS:** 3.40–4.x
**License:** Plugin code: GPL-2.0-or-later. Bundled quasigeoid data: CC BY 4.0 (separate terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).

## Features

- Live NMEA GNSS position, fix/differential status, satellite count and PDOP.
- Average a configurable number of GNSS epochs into a 3D point measurement.
- Optional measurement quality rules, stale-fix/PDOP/correction warnings, outlier filtering and stability display.
- GeoPackage creation and validation with the required QNSS attributes. Existing files are not overwritten or converted; user-added fields are accepted.
- Choose one of EPSG:4647, EPSG:25832, EPSG:5650 or EPSG:25833 for new GeoPackages. Existing supported QNSS GeoPackages use their own CRS.
- Optional DHHN2016 height attribute using the bundled GCG2016/2023 quasigeoid grid. If disabled or outside raster coverage, `Höhe_NHN` is stored as `NULL`; the measurement is still saved.
- Configurable antenna height, subtracted from the ellipsoidal and DHHN2016 height values.
- Persisted serial baud rate and optional QGIS attribute form for user-added GeoPackage fields after each measurement.
- User-added fields appear in the plugin table and can be edited there. QNSS measurement fields are read-only; fields can only be created or removed through QGIS.
- Stakeout from a selected point feature, with a map-picked helper point.
- German and English interface, selected from the QGIS language setting.

## Requirements

- QGIS with the `qgis.PyQt.QtSerialPort` module available.
- A GNSS receiver that outputs NMEA sentences. GGA is required for position/fix; GSA supplies PDOP where supported by the receiver.
- A serial connection to the receiver. The operating system and QGIS installation must expose the corresponding port.

The bundled quasigeoid grid is for Germany and provides DHHN2016 heights. Outside its coverage, the `Höhe_NHN` attribute is `NULL`. Coordinate transformation availability depends on the installed QGIS/PROJ coordinate operation databases.

## Installation

### From the QGIS Plugin Repository

After publication, search for **QNSS** in **Plugins → Manage and Install Plugins** and install it.

### Manual installation

1. Download or clone this repository.
2. Copy the `QNSS` directory (containing `metadata.txt` and `__init__.py`) into the active QGIS profile's `python/plugins` directory.
3. Restart QGIS, open **Plugins → Manage and Install Plugins**, and enable **QNSS**.

## Use

1. Open QNSS from its toolbar icon or the Plugins menu.
2. Select a serial port and baud rate, then connect to the receiver.
3. In **Settings**, choose the CRS for new GeoPackages, set the antenna height, configure quality options, and choose whether to open the QGIS form for extra fields. The selected baud rate is saved automatically.
4. Create a new GeoPackage or open an existing QNSS GeoPackage. Existing files are checked before they are loaded and are not modified when their schema is unsupported.
5. Set the number of epochs and start a measurement. QNSS averages accepted epochs and saves a point when the count is reached.
6. For stakeout, select a point in an active point layer, transfer it to the stakeout tab, and click the map to set a helper point.

Settings are stored in `settings.json` beside the plugin files. The QGIS interface language is read from the QGIS locale setting; translations are in `i18n/de.json` and `i18n/en.json`.

## GeoPackage schema

The measurement layer is named `messungen`. It requires easting and northing, NHN and ellipsoidal height, PDOP, satellite count, epoch count, GPS time and date. Additional user-created fields are allowed and retained. Coordinates and saved heights are rounded to three decimal places. The `Datum` field uses `YYYY.MM.DD`.

Create extra fields using QGIS before enabling **Open QGIS form for extra attributes after measurement**. The QGIS feature form opens before the measured point is added. QNSS fields are read-only in the form and plugin table; extra fields are shown in the plugin table and can be edited there. QNSS has no controls to create or remove extra fields.

The GeoPackage is a 3D point layer. When the `Höhe_NHN` attribute is `NULL`, the geometry's Z coordinate uses the ellipsoidal height so the feature remains a valid 3D point.

## Development and compatibility

The plugin uses QGIS-provided `qgis.PyQt` and PyQGIS APIs with Qt 5/Qt 6 compatibility helpers.

## Data attribution

The bundled `GCG2016v2023.tif` is based on the BKG GCG2016/2023 quasigeoid dataset. It is distributed under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for attribution and source details.

## Lizenz / License

The QNSS plugin source code is licensed under the GNU General Public License, version 2 or any later version. See [LICENSE](LICENSE). This license does not replace the separate license and attribution requirements for bundled third-party data.

---

# QNSS — GNSS-Vermessung für QGIS

QNSS ist ein andockbares QGIS-Plugin für GNSS-Punktmessungen und Absteckungen. Es liest NMEA-Daten eines Empfängers ein, zeigt Position und Qualitätswerte live an und speichert Messungen in einem GeoPackage.

## Funktionen

- Live-Position, Fix-/Differentialstatus, Satellitenzahl und PDOP.
- Mittelung einer einstellbaren Anzahl GNSS-Epochen zu einem 3D-Punkt.
- Optionale Qualitätsregeln, Warnungen, Ausreißerprüfung und Stabilitätsanzeige.
- Erstellung und Prüfung von GeoPackages mit festem QNSS-Attributschema. Vorhandene Dateien werden nicht überschrieben oder konvertiert.
- KBS-Auswahl für neue GeoPackages: EPSG:4647, EPSG:25832, EPSG:5650 oder EPSG:25833.
- Optionale DHHN2016-Höhe mit dem mitgelieferten GCG2016/2023-Quasigeoid. Wenn die Option ausgeschaltet oder die Position außerhalb der Rasterabdeckung ist, wird `Höhe_NHN` als `NULL` gespeichert; die Messung wird trotzdem gespeichert.
- Absteckung zu einem ausgewählten Punkt mit Kartenklick als Hilfspunkt.
- Einstellbare Antennenhöhe; sie wird von ellipsoidischer Höhe und DHHN2016-Höhe abgezogen.
- Die zuletzt gewählte Baudrate bleibt gespeichert. Optional öffnet sich nach einer Messung das QGIS-Attributformular für zusätzliche GeoPackage-Felder.
- Zusätzliche Attribute werden in der Plugin-Tabelle angezeigt und können dort bearbeitet werden. QNSS-Attribute bleiben schreibgeschützt. Zusätzliche Felder müssen in QGIS angelegt oder entfernt werden.
- Deutsche und englische Oberfläche gemäß QGIS-Spracheinstellung.

## Voraussetzungen und Installation

Benötigt wird eine QGIS-Installation mit `qgis.PyQt.QtSerialPort` sowie ein GNSS-Empfänger, der NMEA-Sätze ausgibt. Für die Installation aus dem Quellcode den Ordner `QNSS` (mit `metadata.txt` und `__init__.py`) in den Plugin-Ordner des aktiven QGIS-Profils kopieren, QGIS neu starten und QNSS im Plugin-Manager aktivieren.

Die Einstellungen liegen in `settings.json`, die Übersetzungen in `i18n/`. Die Baudrate wird gespeichert. Die Antennenhöhe wird von beiden gespeicherten Höhenwerten abgezogen. Das Quasigeoid-Raster deckt Deutschland ab; außerhalb der Rasterabdeckung ist das Attribut `Höhe_NHN` `NULL`.

Ein QNSS-GeoPackage darf zusätzliche, zuvor in QGIS angelegte Attribute enthalten. Wenn die entsprechende Option aktiviert ist, öffnet sich nach dem Messen das normale QGIS-Attributformular. Die QNSS-Attribute sind dort und in der Plugin-Tabelle schreibgeschützt. Zusatzattribute werden in der Plugin-Tabelle angezeigt und sind dort bearbeitbar; Felder erstellen oder löschen kann man weiterhin nur über QGIS.

Der Plugin-Code steht unter GPL-2.0-or-later. Für das mitgelieferte BKG-Quasigeoid gelten separate CC BY 4.0-Bedingungen und Quellenangaben; siehe [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
