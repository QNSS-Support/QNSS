# QNSS

QNSS is a QGIS plugin for GNSS point measurements and stakeout. It reads NMEA data from a serially connected receiver, averages GNSS epochs, and saves the results to a GeoPackage.

## Requirements

- QGIS 3.44 through 4.x with `qgis.PyQt.QtSerialPort` available.
- A GNSS receiver outputting NMEA; GGA is required for position and fix.
- Optional NMEA GSA and GST sentences provide PDOP and accuracy estimates.

## Use

Enable QNSS from the QGIS Plugin Manager and open it from the toolbar or Plugins menu. Connect to the receiver, create a GeoPackage or open a valid QNSS GeoPackage, set the epoch count, and start a measurement. For stakeout, select a point feature and choose a helper point on the map.

New GeoPackages can use EPSG:4647, EPSG:25832, EPSG:5650 or EPSG:25833. Settings are stored in `settings.json`; the interface is available in German and English.

The bundled GCG2016/2023 quasigeoid grid provides DHHN2016 height information for Germany. If DHHN height storage is disabled or a position is outside the grid, the `Höhe_NHN` attribute is `NULL`. See `THIRD_PARTY_NOTICES.md` for BKG attribution and data licensing.

## Other

AI-Assisted Code.
Only tested on Windows.

## License

QNSS source code: GPL-2.0-or-later (`LICENSE`). Bundled quasigeoid data: CC BY 4.0 (`THIRD_PARTY_NOTICES.md`).
