"""Dockable GNSS surveying interface."""
import os
import json
import statistics
import math
import time
from datetime import date
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (QDockWidget, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QTabWidget, QLabel, QPushButton, QComboBox, QSpinBox, QDoubleSpinBox, QTableWidget,
    QTableWidgetItem, QFileDialog, QMessageBox, QGroupBox, QProgressBar, QCheckBox,
    QAbstractItemView, QScrollArea)
from qgis.PyQt.QtSerialPort import QSerialPort, QSerialPortInfo
from qgis.core import (QgsProject, QgsCoordinateReferenceSystem, QgsCoordinateTransform,
    QgsPointXY, QgsVectorLayer, QgsFeature, QgsGeometry, QgsField, QgsFields,
    QgsVectorFileWriter, QgsVectorLayerUtils, QgsWkbTypes, QgsRasterLayer, QgsPoint)
from qgis.gui import QgsMapToolEmitPoint, QgsVertexMarker

from .nmea import NmeaParser
from .i18n import Translator
from .compat import (DOCK_LEFT, DOCK_RIGHT, SERIAL_READ_ONLY, SELECT_ROWS,
    EDIT_TRIGGERS, ITEM_IS_EDITABLE, FILE_ACCEPT_SAVE, FILE_ANY_FILE, FILE_DONT_CONFIRM_OVERWRITE,
    FIELD_DOUBLE, FIELD_INT, FIELD_STRING, GEOMETRY_POINT, WRITER_NO_ERROR,
    MARKER_ICON_CROSS, MESSAGE_YES, MESSAGE_NO)


class SurveyDock(QDockWidget):
    def __init__(self, iface):
        super().__init__("QNSS", iface.mainWindow())
        self.iface = iface
        self.setObjectName("QNSSDock")
        self.setAllowedAreas(DOCK_LEFT | DOCK_RIGHT)
        self.settings_path = os.path.join(os.path.dirname(__file__), "settings.json")
        self._settings_write_failed = False
        self.t = Translator()
        self.preferences = self._load_preferences()
        self.serial = QSerialPort(self)
        self.parser = NmeaParser()
        self.serial.readyRead.connect(self._read_serial)
        self._buffer = bytearray()
        self.epochs = []
        self._measuring = False
        self.layer = None
        self.geoid = None
        self.current_fix = None
        self.last_fix_monotonic = None
        self.connection_started_monotonic = None
        self.target = None
        self.helper = None
        self.map_tool = None
        self.position_marker = None
        self._build_ui()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_stake)
        self.timer.start(500)
        self._ports_refresh()

    def _load_preferences(self):
        defaults = {
            "rules_enabled": True, "min_quality_enabled": False, "min_quality_rank": 4,
            "stale_enabled": True, "stale_seconds": 5.0,
            "pdop_enabled": True, "pdop_limit": 3.0, "correction_enabled": True,
            "outlier_enabled": True, "outlier_xy": 0.50, "outlier_z": 0.75,
            "stability_enabled": True, "stability_xy": 0.05, "stability_z": 0.10,
            "gpkg_epsg": "EPSG:4647", "store_nhn_height": True,
            "antenna_height": 0.0, "baud_rate": "115200",
            "capture_extra_attributes": False,
        }
        try:
            with open(self.settings_path, "r", encoding="utf-8") as settings_file:
                stored = json.load(settings_file)
            if not isinstance(stored, dict):
                stored = {}
        except (OSError, json.JSONDecodeError):
            stored = {}
        values = {}
        for key, default in defaults.items():
            value = stored.get(key, default)
            try:
                if isinstance(default, bool):
                    values[key] = value if isinstance(value, bool) else str(value).lower() in ("1", "true", "yes")
                elif isinstance(default, int):
                    values[key] = int(value)
                elif isinstance(default, str):
                    values[key] = str(value)
                else:
                    values[key] = float(value)
            except (TypeError, ValueError):
                values[key] = default
        return values

    def _save_preferences(self, *_):
        if not hasattr(self, "rules_enabled"):
            return
        values = {
            "rules_enabled": self.rules_enabled.isChecked(),
            "min_quality_enabled": self.min_quality_enabled.isChecked(),
            "min_quality_rank": int(self.min_quality.currentData()),
            "stale_enabled": self.stale_enabled.isChecked(),
            "stale_seconds": self.stale_seconds.value(),
            "pdop_enabled": self.pdop_enabled.isChecked(),
            "pdop_limit": self.pdop_limit.value(),
            "correction_enabled": self.correction_enabled.isChecked(),
            "outlier_enabled": self.outlier_enabled.isChecked(),
            "outlier_xy": self.outlier_xy.value(), "outlier_z": self.outlier_z.value(),
            "stability_enabled": self.stability_enabled.isChecked(),
            "stability_xy": self.stability_xy.value(), "stability_z": self.stability_z.value(),
            "gpkg_epsg": self.gpkg_crs.currentData(),
            "store_nhn_height": self.store_nhn_height.isChecked(),
            "antenna_height": self.antenna_height.value(),
            "baud_rate": self.baud.currentText(),
            "capture_extra_attributes": self.capture_extra_attributes.isChecked(),
        }
        temporary_path = self.settings_path + ".tmp"
        try:
            with open(temporary_path, "w", encoding="utf-8") as settings_file:
                json.dump(values, settings_file, ensure_ascii=False, indent=2)
                settings_file.write("\n")
            os.replace(temporary_path, self.settings_path)
            self._settings_write_failed = False
        except OSError as error:
            if not self._settings_write_failed:
                QMessageBox.warning(self, self.t("settings.save.title"),
                                    self.t("settings.save.failed", error=str(error)))
            self._settings_write_failed = True
        self.preferences = values
        self._update_settings_enabled()
        self._update_runtime_warnings()

    def _update_settings_enabled(self, *_):
        master = self.rules_enabled.isChecked()
        for widget in (self.min_quality_enabled, self.stale_enabled, self.pdop_enabled,
                       self.correction_enabled, self.outlier_enabled, self.stability_enabled):
            widget.setEnabled(master)
        self.min_quality.setEnabled(master and self.min_quality_enabled.isChecked())
        self.stale_seconds.setEnabled(master and self.stale_enabled.isChecked())
        self.pdop_limit.setEnabled(master and self.pdop_enabled.isChecked())
        for widget, enabled in ((self.outlier_xy, self.outlier_enabled.isChecked()),
                                (self.outlier_z, self.outlier_enabled.isChecked()),
                                (self.stability_xy, self.stability_enabled.isChecked()),
                                (self.stability_z, self.stability_enabled.isChecked())):
            widget.setEnabled(master and enabled)
        if hasattr(self, "stability_label"):
            self.stability_label.setVisible(master and self.stability_enabled.isChecked())

    @staticmethod
    def _double_setting(value, minimum, maximum, decimals, suffix=" m"):
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setDecimals(decimals)
        spin.setSingleStep(0.01 if decimals > 1 else 0.5)
        spin.setSuffix(suffix)
        spin.setValue(value)
        return spin

    def _build_ui(self):
        root = QWidget(self)
        outer = QVBoxLayout(root)
        conn = QGroupBox(self.t("dock.connection.group"))
        row = QHBoxLayout(conn)
        self.port = QComboBox()
        self.baud = QComboBox(); self.baud.addItems(["4800", "9600", "19200", "38400", "57600", "115200"])
        baud_index = self.baud.findText(self.preferences["baud_rate"])
        self.baud.setCurrentIndex(baud_index if baud_index >= 0 else self.baud.findText("115200"))
        refresh = QPushButton("↻"); refresh.setToolTip(self.t("dock.connection.refresh")); refresh.clicked.connect(self._ports_refresh)
        self.connect_btn = QPushButton(self.t("dock.action.connect")); self.connect_btn.clicked.connect(self._toggle_serial)
        row.addWidget(QLabel("COM")); row.addWidget(self.port, 1); row.addWidget(QLabel("Baud")); row.addWidget(self.baud); row.addWidget(refresh); row.addWidget(self.connect_btn)
        outer.addWidget(conn)
        self.status = QLabel(self.t("dock.status.disconnected"))
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        self.warning_banner = QLabel("")
        self.warning_banner.setWordWrap(True)
        self.warning_banner.setStyleSheet("color: #9a5b00; font-weight: bold;")
        outer.addWidget(self.warning_banner)
        self.tabs = QTabWidget()
        self.measure_tab = QWidget(); self._build_measure(self.measure_tab)
        self.stake_tab = QWidget(); self._build_stake(self.stake_tab)
        self.settings_tab = QWidget(); self._build_settings(self.settings_tab)
        self.tabs.addTab(self.measure_tab, self.t("dock.tab.measure"))
        self.tabs.addTab(self.stake_tab, self.t("dock.tab.stake"))
        self.tabs.addTab(self.settings_tab, self.t("dock.tab.settings"))
        outer.addWidget(self.tabs, 1)
        self.setWidget(root)

    def _build_measure(self, tab):
        layout = QVBoxLayout(tab)
        self.live_group = QGroupBox(self.t("dock.position.group", crs=self._measurement_crs().authid()))
        live = self.live_group
        form = QFormLayout(live)
        self.live_xy = QLabel("–"); self.live_h = QLabel("–"); self.live_quality = QLabel("–"); self.live_meta = QLabel("–")
        form.addRow(self.t("dock.position.coordinates"), self.live_xy); form.addRow(self.t("dock.position.heights"), self.live_h)
        form.addRow(self.t("dock.position.quality"), self.live_quality); form.addRow(self.t("dock.position.satellites_pdop"), self.live_meta)
        layout.addWidget(live)
        position_row = QHBoxLayout()
        self.show_position = QCheckBox(self.t("dock.position.show"))
        self.show_position.toggled.connect(self._toggle_position_marker)
        self.zoom_position = QPushButton(self.t("dock.position.zoom"))
        self.zoom_position.clicked.connect(self._zoom_to_position)
        self.zoom_position.setEnabled(False)
        position_row.addWidget(self.show_position); position_row.addWidget(self.zoom_position)
        layout.addLayout(position_row)
        controls = QHBoxLayout()
        self.epoch_count = QSpinBox(); self.epoch_count.setRange(1, 10000); self.epoch_count.setValue(10); self.epoch_count.setSuffix(self.t("dock.measure.epochs_suffix"))
        self.start_btn = QPushButton(self.t("dock.measure.start")); self.start_btn.clicked.connect(self._start_measurement)
        self.stop_btn = QPushButton(self.t("dock.measure.save")); self.stop_btn.setEnabled(False); self.stop_btn.clicked.connect(self._finish_measurement)
        controls.addWidget(self.epoch_count); controls.addWidget(self.start_btn); controls.addWidget(self.stop_btn)
        layout.addLayout(controls)
        self.progress = QProgressBar(); self.progress.setRange(0, 10); self.progress.setValue(0); layout.addWidget(self.progress)
        self.stability_label = QLabel("")
        layout.addWidget(self.stability_label)
        file_row = QHBoxLayout()
        self.layer_label = QLabel(self.t("dock.gpkg.none"))
        open_btn = QPushButton(self.t("dock.gpkg.open")); open_btn.clicked.connect(self._open_gpkg)
        create_btn = QPushButton(self.t("dock.gpkg.create")); create_btn.clicked.connect(self._create_gpkg_dialog)
        file_row.addWidget(self.layer_label, 1); file_row.addWidget(open_btn); file_row.addWidget(create_btn)
        layout.addLayout(file_row)
        self.table = QTableWidget(0, 1)
        self.table_field_names = ["fid"]
        self._table_updating = False
        self.table.setHorizontalHeaderLabels([self.t("table.fid")])
        self.table.setSelectionBehavior(SELECT_ROWS); self.table.setEditTriggers(EDIT_TRIGGERS)
        self.table.itemChanged.connect(self._table_item_changed)
        layout.addWidget(self.table, 1)
        actions = QHBoxLayout()
        reload_btn = QPushButton(self.t("table.refresh"))
        reload_btn.setToolTip(self.t("table.refresh.tip"))
        reload_btn.clicked.connect(self._refresh_table)
        delete_btn = QPushButton(self.t("table.delete")); delete_btn.clicked.connect(self._delete_selected)
        actions.addWidget(reload_btn); actions.addWidget(delete_btn); layout.addLayout(actions)

    def _build_settings(self, tab):
        layout = QVBoxLayout(tab)
        scroll = QScrollArea(tab)
        scroll.setWidgetResizable(True)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        scroll.setWidget(content)
        layout.addWidget(scroll)
        layout = content_layout
        self.rules_enabled = QCheckBox(self.t("settings.master"))
        self.rules_enabled.setChecked(self.preferences["rules_enabled"])
        layout.addWidget(self.rules_enabled)

        crs_form = QFormLayout()
        self.gpkg_crs = QComboBox()
        self._supported_crs = []
        for authid in ("EPSG:4647", "EPSG:25832", "EPSG:5650", "EPSG:25833"):
            crs = QgsCoordinateReferenceSystem(authid)
            if crs.isValid():
                self._supported_crs.append(crs)
                self.gpkg_crs.addItem(f"{authid} — {crs.description()}", authid)
        crs_index = self.gpkg_crs.findData(self.preferences["gpkg_epsg"])
        self.gpkg_crs.setCurrentIndex(crs_index if crs_index >= 0 else 0)
        self.preferences["gpkg_epsg"] = self.gpkg_crs.currentData()
        self.gpkg_crs.currentIndexChanged.connect(self._refresh_crs_labels)
        crs_form.addRow(self.t("settings.gpkg.crs"), self.gpkg_crs)
        layout.addLayout(crs_form)
        self.store_nhn_height = QCheckBox(self.t("settings.height.nhn"))
        self.store_nhn_height.setChecked(self.preferences["store_nhn_height"])
        layout.addWidget(self.store_nhn_height)
        self.antenna_height = self._double_setting(self.preferences["antenna_height"], 0.0, 20.0, 3)
        height_form = QFormLayout()
        height_form.addRow(self.t("settings.antenna.height"), self.antenna_height)
        layout.addLayout(height_form)
        self.capture_extra_attributes = QCheckBox(self.t("settings.capture.extra_attributes"))
        self.capture_extra_attributes.setChecked(self.preferences["capture_extra_attributes"])
        layout.addWidget(self.capture_extra_attributes)

        quality = QGroupBox(self.t("settings.quality.group"))
        qrow = QHBoxLayout(quality)
        self.min_quality_enabled = QCheckBox(self.t("stake.quality.minimum"))
        self.min_quality_enabled.setChecked(self.preferences["min_quality_enabled"])
        self.min_quality = QComboBox()
        for label_key, rank in (("settings.quality.autonomous", 1), ("settings.quality.dgps", 4),
                                ("settings.quality.rtk_float", 5), ("settings.quality.rtk_fixed", 6)):
            label = self.t(label_key)
            self.min_quality.addItem(label, rank)
        index = self.min_quality.findData(self.preferences["min_quality_rank"])
        self.min_quality.setCurrentIndex(max(0, index))
        qrow.addWidget(self.min_quality_enabled); qrow.addWidget(self.min_quality, 1)
        layout.addWidget(quality)

        warnings = QGroupBox(self.t("settings.warnings.group"))
        wform = QFormLayout(warnings)
        self.stale_enabled = QCheckBox(self.t("settings.stale.enabled"))
        self.stale_enabled.setChecked(self.preferences["stale_enabled"])
        self.stale_seconds = self._double_setting(self.preferences["stale_seconds"], 1.0, 120.0, 1, self.t("settings.stale.seconds"))
        wform.addRow(self.stale_enabled, self.stale_seconds)
        self.pdop_enabled = QCheckBox(self.t("settings.pdop.enabled"))
        self.pdop_enabled.setChecked(self.preferences["pdop_enabled"])
        self.pdop_limit = self._double_setting(self.preferences["pdop_limit"], 1.0, 50.0, 1, "")
        wform.addRow(self.pdop_enabled, self.pdop_limit)
        self.correction_enabled = QCheckBox(self.t("settings.corrections.enabled"))
        self.correction_enabled.setChecked(self.preferences["correction_enabled"])
        wform.addRow(self.correction_enabled)
        layout.addWidget(warnings)

        outliers = QGroupBox(self.t("settings.outliers.group"))
        oform = QFormLayout(outliers)
        self.outlier_enabled = QCheckBox(self.t("settings.outliers.enabled"))
        self.outlier_enabled.setChecked(self.preferences["outlier_enabled"])
        self.outlier_xy = self._double_setting(self.preferences["outlier_xy"], 0.01, 20.0, 3)
        self.outlier_z = self._double_setting(self.preferences["outlier_z"], 0.01, 50.0, 3)
        oform.addRow(self.outlier_enabled)
        oform.addRow(self.t("settings.outliers.xy"), self.outlier_xy)
        oform.addRow(self.t("settings.outliers.height"), self.outlier_z)
        layout.addWidget(outliers)

        stability = QGroupBox(self.t("settings.stability.group"))
        sform = QFormLayout(stability)
        self.stability_enabled = QCheckBox(self.t("settings.stability.enabled"))
        self.stability_enabled.setChecked(self.preferences["stability_enabled"])
        self.stability_xy = self._double_setting(self.preferences["stability_xy"], 0.001, 5.0, 3)
        self.stability_z = self._double_setting(self.preferences["stability_z"], 0.001, 10.0, 3)
        sform.addRow(self.stability_enabled)
        sform.addRow(self.t("settings.stability.xy"), self.stability_xy)
        sform.addRow(self.t("settings.stability.height"), self.stability_z)
        layout.addWidget(stability)
        layout.addStretch(1)

        toggles = (self.rules_enabled, self.min_quality_enabled, self.stale_enabled,
                   self.pdop_enabled, self.correction_enabled, self.outlier_enabled,
                   self.stability_enabled, self.store_nhn_height,
                   self.capture_extra_attributes)
        for widget in toggles:
            widget.toggled.connect(self._save_preferences)
        self.gpkg_crs.currentIndexChanged.connect(self._save_preferences)
        for widget in (self.min_quality,):
            widget.currentIndexChanged.connect(self._save_preferences)
        for widget in (self.stale_seconds, self.pdop_limit, self.outlier_xy, self.outlier_z,
                       self.stability_xy, self.stability_z):
            widget.valueChanged.connect(self._save_preferences)
        self.antenna_height.valueChanged.connect(self._save_preferences)
        self.baud.currentTextChanged.connect(self._save_preferences)
        self._update_settings_enabled()

    def _build_stake(self, tab):
        layout = QVBoxLayout(tab)
        info = QLabel(self.t("stake.info"))
        info.setWordWrap(True); layout.addWidget(info)
        self.target_label = QLabel(self.t("stake.target.none"))
        select = QPushButton(self.t("stake.target.take")); select.clicked.connect(self._set_target_from_selection)
        layout.addWidget(select); layout.addWidget(self.target_label)
        self.pick_btn = QPushButton(self.t("stake.helper.pick")); self.pick_btn.clicked.connect(self._activate_helper_pick)
        layout.addWidget(self.pick_btn)
        box = QGroupBox(self.t("stake.group"))
        f = QFormLayout(box)
        self.distance_label = QLabel("–"); self.station_label = QLabel("–"); self.offset_label = QLabel("–"); self.bearing_label = QLabel("–")
        f.addRow(self.t("stake.distance"), self.distance_label); f.addRow(self.t("stake.abscissa"), self.station_label)
        f.addRow(self.t("stake.ordinate"), self.offset_label); f.addRow(self.t("stake.bearing"), self.bearing_label)
        self.stake_quality_value = QLabel("–"); self.stake_meta_value = QLabel("–")
        f.addRow(self.t("dock.position.quality"), self.stake_quality_value)
        f.addRow(self.t("dock.position.satellites_pdop"), self.stake_meta_value)
        layout.addWidget(box); layout.addStretch(1)
        self.helper_label = QLabel(self.t("stake.helper.none")); layout.addWidget(self.helper_label)

    def _ports_refresh(self):
        current = self.port.currentData()
        self.port.clear()
        for info in QSerialPortInfo.availablePorts():
            self.port.addItem(self.t("dock.port.item", name=info.portName(),
                                     description=info.description()), info.portName())
        if current:
            ix = self.port.findData(current)
            if ix >= 0: self.port.setCurrentIndex(ix)

    def _toggle_serial(self):
        if self.serial.isOpen():
            self.serial.close(); self.connection_started_monotonic = None
            self.connect_btn.setText(self.t("dock.action.connect")); self.status.setText(self.t("dock.status.disconnected"))
            self._update_runtime_warnings()
            return
        name = self.port.currentData()
        if not name:
            QMessageBox.warning(self, self.t("dialog.gnss.title"), self.t("dialog.gnss.no_port")); return
        self.serial.setPortName(name); self.serial.setBaudRate(int(self.baud.currentText()))
        if not self.serial.open(SERIAL_READ_ONLY):
            QMessageBox.critical(self, self.t("dialog.gnss.connection.title"),
                                 self.t("dock.status.read_error") + ": " + self.serial.errorString()); return
        self.connection_started_monotonic = time.monotonic()
        self.last_fix_monotonic = None
        self.connect_btn.setText(self.t("dock.action.disconnect"))
        self.status.setText(self.t("dock.status.connected_wait", name=name))
        self._update_runtime_warnings()

    def _read_serial(self):
        self._buffer.extend(bytes(self.serial.readAll()))
        while b"\n" in self._buffer:
            raw, _, rest = self._buffer.partition(b"\n"); self._buffer = bytearray(rest)
            fix = self.parser.feed(raw.decode("ascii", errors="ignore"))
            if fix: self._handle_fix(fix)

    def _handle_fix(self, fix):
        xy = self._to_project(fix.longitude, fix.latitude)
        ellipsoid_height = fix.ellipsoid_height - self.antenna_height.value()
        nhn = self._height_nhn(fix.longitude, fix.latitude, ellipsoid_height)
        self.current_fix = (fix, xy, nhn)
        self.last_fix_monotonic = time.monotonic()
        self.live_xy.setText(self.t("dock.position.coordinates_value", x=xy.x(), y=xy.y()))
        self.live_h.setText(self.t("dock.position.heights_value", ellipsoid=ellipsoid_height, nhn=nhn)
                            if nhn is not None else self.t("dock.position.height_outside", ellipsoid=ellipsoid_height))
        fix_status = self._fix_status(fix)
        self.live_quality.setText(fix_status)
        self.live_meta.setText(f"{fix.satellites} / {self._number(fix.pdop, 2)}")
        self.status.setText(self.t("dock.status.fix", status=fix_status, satellites=fix.satellites,
                                   pdop=self._number(fix.pdop, 2)))
        self.zoom_position.setEnabled(True)
        if self.show_position.isChecked():
            self._show_fix_on_canvas(xy)
        if self._measuring and self._measurement_fix_accepted(fix):
            self.epochs.append((fix, xy, nhn, ellipsoid_height))
            self.progress.setValue(len(self.epochs))
            self._update_stability()
            if len(self.epochs) >= self.epoch_count.value(): self._finish_measurement()
        self._update_runtime_warnings()

    def _measurement_fix_accepted(self, fix):
        if fix.quality <= 0:
            return False
        if not self.rules_enabled.isChecked() or not self.min_quality_enabled.isChecked():
            return True
        return fix.quality_rank >= int(self.min_quality.currentData())

    def _fix_status(self, fix):
        if (fix.quality == 1 and fix.correction_age is not None and fix.station_id
                and fix.status.startswith("Autonom")):
            return self.t("fix.autonomous_corrections", age=fix.correction_age,
                          station=fix.station_id)
        keys = {
            "Kein Fix": "fix.status.none", "Autonom": "fix.status.autonomous",
            "DGPS": "fix.status.dgps", "PPS": "fix.status.pps",
            "RTK Fix": "fix.status.rtk_fixed", "RTK Float": "fix.status.rtk_float",
            "Koppelnavigation": "fix.status.dead_reckoning", "Manuell": "fix.status.manual",
            "Simulator": "fix.status.simulator", "Präzise Position": "fix.status.precise",
        }
        key = keys.get(fix.status)
        return self.t(key) if key else self.t("fix.status.quality", quality=fix.quality)

    def _update_stability(self):
        if not (self.rules_enabled.isChecked() and self.stability_enabled.isChecked()
                and self._measuring and self.epochs):
            self.stability_label.clear()
            return None
        xs = [entry[1].x() for entry in self.epochs]
        ys = [entry[1].y() for entry in self.epochs]
        hs = [entry[3] for entry in self.epochs]
        mean_x, mean_y, mean_h = statistics.mean(xs), statistics.mean(ys), statistics.mean(hs)
        xy_rms = math.sqrt(statistics.mean((x - mean_x) ** 2 + (y - mean_y) ** 2
                                           for x, y in zip(xs, ys)))
        h_rms = math.sqrt(statistics.mean((h - mean_h) ** 2 for h in hs))
        self.stability_label.setText(self.t("settings.stability.value", count=len(self.epochs),
                                            xy=xy_rms, height=h_rms))
        return xy_rms, h_rms

    def _update_runtime_warnings(self):
        if not hasattr(self, "warning_banner"):
            return
        warnings = []
        if self.rules_enabled.isChecked():
            now = time.monotonic()
            if self.stale_enabled.isChecked() and self.serial.isOpen():
                reference = self.last_fix_monotonic or self.connection_started_monotonic
                if reference is not None:
                    age = now - reference
                    if age > self.stale_seconds.value():
                        warnings.append(self.t("warning.stale", age=age))
            if self.current_fix:
                fix = self.current_fix[0]
                if (self.pdop_enabled.isChecked() and fix.pdop is not None
                        and fix.pdop > self.pdop_limit.value()):
                    warnings.append(self.t("warning.pdop", pdop=fix.pdop, limit=self.pdop_limit.value()))
                if self.correction_enabled.isChecked() and fix.quality_rank < 4:
                    warnings.append(self.t("warning.corrections", status=self._fix_status(fix)))
            spread = self._update_stability()
            if (spread and self.stability_enabled.isChecked()
                    and (spread[0] > self.stability_xy.value()
                         or spread[1] > self.stability_z.value())):
                warnings.append(self.t("warning.stability"))
        else:
            self._update_stability()
        self.warning_banner.setText(self.t("warning.prefix") + "\n⚠ ".join(warnings) if warnings else "")

    def _toggle_position_marker(self, enabled):
        if not enabled:
            if self.position_marker:
                self.position_marker.hide()
            return
        if self.current_fix:
            self._show_fix_on_canvas(self.current_fix[1])

    def _show_fix_on_canvas(self, position):
        canvas = self.iface.mapCanvas()
        canvas_crs = canvas.mapSettings().destinationCrs()
        map_point = QgsCoordinateTransform(self._measurement_crs(), canvas_crs,
                                           QgsProject.instance()).transform(position)
        if self.position_marker is None:
            self.position_marker = QgsVertexMarker(canvas)
            self.position_marker.setIconType(MARKER_ICON_CROSS)
            self.position_marker.setIconSize(16)
            self.position_marker.setColor(QColor(220, 35, 35))
            self.position_marker.setPenWidth(3)
        self.position_marker.setCenter(map_point)
        self.position_marker.show()

    def _zoom_to_position(self):
        if self.current_fix is None:
            return
        canvas = self.iface.mapCanvas()
        map_point = QgsCoordinateTransform(self._measurement_crs(),
            canvas.mapSettings().destinationCrs(), QgsProject.instance()).transform(self.current_fix[1])
        canvas.setCenter(map_point)
        canvas.zoomScale(1000)
        canvas.refresh()

    def _to_project(self, lon, lat):
        src = QgsCoordinateReferenceSystem("EPSG:4258")
        dst = self._measurement_crs()
        return QgsCoordinateTransform(src, dst, QgsProject.instance()).transform(QgsPointXY(lon, lat))

    def _measurement_crs(self):
        if self.layer and self.layer.isValid():
            return self.layer.crs()
        authid = self.gpkg_crs.currentData() if hasattr(self, "gpkg_crs") else self.preferences.get("gpkg_epsg", "EPSG:4647")
        return QgsCoordinateReferenceSystem(authid or "EPSG:4647")

    def _refresh_crs_labels(self, *_):
        if hasattr(self, "live_group"):
            self.live_group.setTitle(self.t("dock.position.group", crs=self._measurement_crs().authid()))
        if self.current_fix is not None and (not self.layer or not self.layer.isValid()):
            fix, _old_xy, nhn = self.current_fix
            xy = self._to_project(fix.longitude, fix.latitude)
            self.current_fix = (fix, xy, nhn)
            self.live_xy.setText(self.t("dock.position.coordinates_value", x=xy.x(), y=xy.y()))
            if self.show_position.isChecked():
                self._show_fix_on_canvas(xy)

    def _height_nhn(self, lon, lat, ellipsoid_h):
        path = os.path.join(os.path.dirname(__file__), "GCG2016v2023.tif")
        if self.geoid is None:
            self.geoid = QgsRasterLayer(path, "", "gdal")
        raster = self.geoid
        if not raster.isValid(): return None
        try:
            pt = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4258"), raster.crs(), QgsProject.instance()).transform(QgsPointXY(lon, lat))
            val, ok = raster.dataProvider().sample(pt, 1)
            return ellipsoid_h - val if ok and val is not None else None
        except Exception:
            return None

    @staticmethod
    def _number(value, digits=3):
        return "–" if value is None else f"{value:.{digits}f}"

    def _open_gpkg(self):
        path, _ = QFileDialog.getOpenFileName(self, self.t("gpkg.open.title"), "", self.t("gpkg.filter"))
        if not path: return
        layer = QgsVectorLayer(f"{path}|layername=messungen", self.t("gpkg.layer.name"), "ogr")
        if not self._is_plugin_layer(layer):
            QMessageBox.warning(self, self.t("gpkg.invalid.title"), self.t("gpkg.invalid"))
            return
        self._activate_gpkg(path, layer)

    def _create_gpkg_dialog(self):
        dialog = QFileDialog(self, self.t("gpkg.create.title"))
        dialog.setAcceptMode(FILE_ACCEPT_SAVE)
        dialog.setFileMode(FILE_ANY_FILE)
        dialog.setNameFilter(self.t("gpkg.filter"))
        dialog.setDefaultSuffix("gpkg")
        dialog.setOption(FILE_DONT_CONFIRM_OVERWRITE, True)
        run_dialog = getattr(dialog, "exec", None) or getattr(dialog, "exec_")
        if not run_dialog(): return
        selected = dialog.selectedFiles()
        if not selected: return
        path = selected[0]
        if not path.lower().endswith(".gpkg"): path += ".gpkg"
        if os.path.exists(path):
            QMessageBox.information(self, self.t("gpkg.exists.title"), self.t("gpkg.exists"))
            return
        self._create_gpkg(path)

    def _is_plugin_layer(self, layer):
        if not layer or not layer.isValid():
            return False
        expected = self._required_plugin_schema()
        actual = {field.name(): field.type() for field in layer.fields() if field.name().lower() != "fid"}
        return (all(actual.get(name) == field_type for name, field_type in expected.items())
                and QgsWkbTypes.geometryType(layer.wkbType()) == GEOMETRY_POINT
                and QgsWkbTypes.hasZ(layer.wkbType())
                and layer.crs().authid() in {crs.authid() for crs in self._supported_crs})

    @staticmethod
    def _required_plugin_schema():
        return {
            "Rechtswert": FIELD_DOUBLE, "Hochwert": FIELD_DOUBLE,
            "PDOP": FIELD_DOUBLE,
            "Satelliten": FIELD_INT, "Höhe_NHN": FIELD_DOUBLE,
            "Höhe_Ellipsoid": FIELD_DOUBLE,
            "Epochen": FIELD_INT, "Uhrzeit_GPS": FIELD_STRING,
            "Datum": FIELD_STRING,
        }

    def _set_plugin_fields_read_only(self):
        form_config = self.layer.editFormConfig()
        managed_fields = set(self._required_plugin_schema())
        for index, field in enumerate(self.layer.fields()):
            if field.name() in managed_fields:
                form_config.setReadOnly(index, True)
        self.layer.setEditFormConfig(form_config)

    def _has_extra_attributes(self):
        managed_fields = set(self._required_plugin_schema())
        return any(field.name().lower() != "fid" and field.name() not in managed_fields
                   for field in self.layer.fields())

    @staticmethod
    def _variant_value(value):
        """Return a Python value for Qt 5 QVariant and Qt 6 native values."""
        if value is None:
            return None
        is_null = getattr(value, "isNull", None)
        if callable(is_null) and is_null():
            return None
        unwrap = getattr(value, "value", None)
        return unwrap() if callable(unwrap) else value

    def _activate_gpkg(self, path, candidate):
        wanted = os.path.normcase(os.path.abspath(path))
        existing = None
        for project_layer in QgsProject.instance().mapLayers().values():
            source_path = project_layer.source().split("|", 1)[0]
            if (project_layer.providerType() == "ogr"
                    and os.path.normcase(os.path.abspath(source_path)) == wanted
                    and "layername=messungen" in project_layer.source().lower()
                    and self._is_plugin_layer(project_layer)):
                existing = project_layer
                break
        self.layer = existing or candidate
        self._set_plugin_fields_read_only()
        crs_index = self.gpkg_crs.findData(self.layer.crs().authid())
        if crs_index >= 0:
            self.gpkg_crs.setCurrentIndex(crs_index)
            self.preferences["gpkg_epsg"] = self.layer.crs().authid()
            self._save_preferences()
        self._refresh_crs_labels()
        if existing is None:
            QgsProject.instance().addMapLayer(candidate)
        self.layer_label.setText(os.path.basename(path))
        self._refresh_table()

    def _create_gpkg(self, path):
        fields = QgsFields()
        for name, typ in [("Rechtswert", FIELD_DOUBLE), ("Hochwert", FIELD_DOUBLE), ("Höhe_NHN", FIELD_DOUBLE), ("Höhe_Ellipsoid", FIELD_DOUBLE), ("PDOP", FIELD_DOUBLE), ("Satelliten", FIELD_INT), ("Epochen", FIELD_INT), ("Uhrzeit_GPS", FIELD_STRING), ("Datum", FIELD_STRING)]:
            fields.append(QgsField(name, typ))
        opts = QgsVectorFileWriter.SaveVectorOptions(); opts.driverName = "GPKG"; opts.layerName = "messungen"; opts.fileEncoding = "UTF-8"
        memory = QgsVectorLayer(f"PointZ?crs={self.gpkg_crs.currentData()}", "messungen", "memory")
        memory.dataProvider().addAttributes(list(fields)); memory.updateFields()
        result = QgsVectorFileWriter.writeAsVectorFormatV3(
            memory, path, QgsProject.instance().transformContext(), opts)
        result_is_sequence = isinstance(result, (tuple, list))
        error_code = result[0] if result_is_sequence else result
        if error_code != WRITER_NO_ERROR:
            error_text = next((value for value in result[1:] if isinstance(value, str) and value), "") if result_is_sequence else ""
            QMessageBox.critical(self, self.t("gpkg.write.failed.title"),
                                 error_text or self.t("gpkg.schema.write_error", error=error_code))
            return
        layer = QgsVectorLayer(f"{path}|layername=messungen", self.t("gpkg.layer.name"), "ogr")
        if not self._is_plugin_layer(layer):
            QMessageBox.critical(self, self.t("gpkg.schema.failed.title"), self.t("gpkg.schema.failed"))
            return
        self._activate_gpkg(path, layer)

    def _start_measurement(self):
        if not self.layer or not self.layer.isValid():
            QMessageBox.information(self, self.t("measurement.gpkg.required.title"),
                                    self.t("measurement.gpkg.required")); return
        self.epochs = []; self._measuring = True
        n = self.epoch_count.value(); self.progress.setRange(0, n); self.progress.setValue(0)
        self.start_btn.setEnabled(False); self.stop_btn.setEnabled(True)

    def _finish_measurement(self):
        self._measuring = False; self.start_btn.setEnabled(True); self.stop_btn.setEnabled(False)
        if not self.epochs: return
        raw_fixes = list(self.epochs)
        fixes = self._filter_outliers(raw_fixes)
        rejected = len(raw_fixes) - len(fixes)
        if not fixes:
            QMessageBox.warning(self, self.t("measurement.outliers.all.title"),
                                self.t("measurement.outliers.all"))
            self.epochs = []; self.progress.setValue(0); self.stability_label.clear(); return
        x = round(statistics.mean(item[1].x() for item in fixes), 3)
        y = round(statistics.mean(item[1].y() for item in fixes), 3)
        ell = round(statistics.mean(item[3] for item in fixes), 3)
        heights = [item[2] for item in fixes if item[2] is not None]
        nhn = round(statistics.mean(heights), 3) if heights else None
        stored_nhn = nhn if self.store_nhn_height.isChecked() else None
        geometry = QgsGeometry.fromPoint(QgsPoint(x, y, stored_nhn if stored_nhn is not None else ell))
        first = fixes[-1][0]
        vals = {"Rechtswert": x, "Hochwert": y, "Höhe_NHN": stored_nhn,
                "Höhe_Ellipsoid": ell, "PDOP": first.pdop,
                "Satelliten": int(statistics.mean(a[0].satellites for a in fixes)), "Epochen": len(fixes), "Uhrzeit_GPS": first.utc,
                "Datum": date.today().strftime("%Y.%m.%d")}
        attributes = {self.layer.fields().indexFromName(name): value
                      for name, value in vals.items()
                      if self.layer.fields().indexFromName(name) >= 0}
        f = QgsVectorLayerUtils.createFeature(self.layer, geometry, attributes)
        started_here = not self.layer.isEditable()
        save_error = None
        if started_here and not self.layer.startEditing():
            save_error = self.t("measurement.save.not_started")
        elif not self.layer.addFeature(f):
            save_error = "; ".join(self.layer.commitErrors()) or self.t("measurement.save.add_failed")
            if started_here:
                self.layer.rollBack()
        else:
            form_feature = self.layer.getFeature(f.id())
            if not form_feature.isValid():
                form_feature = f
            if (self.capture_extra_attributes.isChecked() and self._has_extra_attributes()
                    and not self.iface.openFeatureForm(self.layer, form_feature, False, True)):
                if started_here:
                    self.layer.rollBack()
                elif not self.layer.deleteFeature(form_feature.id()):
                    QMessageBox.critical(
                        self, self.t("measurement.save.failed.title"),
                        self.t("measurement.save.failed", error=self.t("measurement.save.add_failed")))
            elif started_here and not self.layer.commitChanges():
                save_error = "; ".join(self.layer.commitErrors())
                self.layer.rollBack()
        if save_error:
            QMessageBox.critical(self, self.t("measurement.save.failed.title"),
                                 self.t("measurement.save.failed", error=save_error))
        self.epochs = []; self.progress.setValue(0); self._refresh_table()
        self.stability_label.clear()
        if rejected:
            QMessageBox.information(self, self.t("measurement.outliers.title"),
                                    self.t("measurement.outliers.removed", count=rejected,
                                           total=len(raw_fixes)))

    def _filter_outliers(self, fixes):
        if not (self.rules_enabled.isChecked() and self.outlier_enabled.isChecked()) or len(fixes) < 3:
            return fixes
        median_x = statistics.median(item[1].x() for item in fixes)
        median_y = statistics.median(item[1].y() for item in fixes)
        median_h = statistics.median(item[3] for item in fixes)
        return [item for item in fixes
                if math.hypot(item[1].x() - median_x, item[1].y() - median_y) <= self.outlier_xy.value()
                and abs(item[3] - median_h) <= self.outlier_z.value()]

    def _refresh_table(self):
        if not self.layer: return
        if not self.layer.isEditable():
            self.layer.reload()
        features = list(self.layer.getFeatures())
        fields = [field for field in self.layer.fields() if field.name().lower() != "fid"]
        self.table_field_names = ["fid"] + [field.name() for field in fields]
        labels = {
            "Rechtswert": "table.easting", "Hochwert": "table.northing",
            "Höhe_NHN": "table.height_nhn", "Höhe_Ellipsoid": "table.height_ellipsoid",
            "PDOP": "table.pdop", "Satelliten": "table.satellites",
            "Epochen": "table.epochs", "Uhrzeit_GPS": "table.gps_time", "Datum": "table.date",
        }
        headers = [self.t("table.fid")]
        headers.extend(self.t(labels[field.name()]) if field.name() in labels else field.name()
                       for field in fields)
        self._table_updating = True
        was_blocked = self.table.blockSignals(True)
        try:
            self.table.setColumnCount(len(self.table_field_names))
            self.table.setHorizontalHeaderLabels(headers)
            self.table.setRowCount(len(features))
            managed_fields = set(self._required_plugin_schema())
            for row, feature in enumerate(features):
                fid_item = QTableWidgetItem(str(feature.id()))
                fid_item.setFlags(fid_item.flags() & ~ITEM_IS_EDITABLE)
                self.table.setItem(row, 0, fid_item)
                for col, field in enumerate(fields, start=1):
                    field_index = self.layer.fields().indexFromName(field.name())
                    value = self._variant_value(feature.attribute(field.name()))
                    if field.name() in ("Rechtswert", "Hochwert", "Höhe_NHN", "Höhe_Ellipsoid") and value is not None:
                        shown = f"{float(value):.3f}"
                    elif field.name() == "PDOP" and value is not None:
                        shown = f"{float(value):.2f}"
                    else:
                        shown = "" if value is None else str(value)
                    item = QTableWidgetItem(shown)
                    if (field.name() in managed_fields or field.isReadOnly()
                            or self.layer.editFormConfig().readOnly(field_index)):
                        item.setFlags(item.flags() & ~ITEM_IS_EDITABLE)
                    self.table.setItem(row, col, item)
            self.table.resizeColumnsToContents()
        finally:
            self.table.blockSignals(was_blocked)
            self._table_updating = False

    def _table_item_changed(self, item):
        if self._table_updating or not self.layer or item.column() <= 0:
            return
        if item.column() >= len(self.table_field_names):
            return
        field_name = self.table_field_names[item.column()]
        if field_name in self._required_plugin_schema():
            return
        fid_item = self.table.item(item.row(), 0)
        if not fid_item:
            return
        field_index = self.layer.fields().indexFromName(field_name)
        if field_index < 0:
            return
        feature_id = int(fid_item.text())
        field = self.layer.fields().at(field_index)
        text = item.text().strip()
        try:
            type_name = field.typeName().lower()
            if text == "":
                value = None
            elif "bool" in type_name:
                value = text.lower() in ("1", "true", "yes", "ja")
            elif field.type() == FIELD_INT or "int" in type_name:
                value = int(text)
            elif field.type() == FIELD_DOUBLE or any(part in type_name for part in ("real", "double", "float", "numeric", "decimal")):
                value = float(text.replace(",", "."))
            else:
                value = text
        except ValueError:
            QMessageBox.warning(self, self.t("table.edit.failed.title"),
                                self.t("table.edit.invalid", field=field_name, value=text))
            self._refresh_table()
            return

        started_here = not self.layer.isEditable()
        if started_here and not self.layer.startEditing():
            QMessageBox.warning(self, self.t("table.edit.failed.title"),
                                self.t("table.edit.failed", error=self.t("table.edit.not_started")))
            self._refresh_table()
            return
        if not self.layer.changeAttributeValue(feature_id, field_index, value):
            if started_here:
                self.layer.rollBack()
            QMessageBox.warning(self, self.t("table.edit.failed.title"),
                                self.t("table.edit.failed", error=field_name))
            self._refresh_table()
            return
        if started_here and not self.layer.commitChanges():
            error = "; ".join(self.layer.commitErrors())
            self.layer.rollBack()
            QMessageBox.warning(self, self.t("table.edit.failed.title"),
                                self.t("table.edit.failed", error=error))
        self._refresh_table()

    def _delete_selected(self):
        if not self.layer: return
        row = self.table.currentRow()
        item = self.table.item(row, 0) if row >= 0 else None
        if not item: return
        fid = int(item.text())
        answer = QMessageBox.question(
            self, self.t("delete.title"),
            self.t("delete.confirm", fid=fid),
            MESSAGE_YES | MESSAGE_NO, MESSAGE_NO)
        if answer != MESSAGE_YES:
            return
        self.layer.startEditing(); self.layer.deleteFeature(fid)
        if not self.layer.commitChanges(): QMessageBox.critical(self, self.t("delete.failed.title"), "; ".join(self.layer.commitErrors()))
        self._refresh_table()

    def _set_target_from_selection(self):
        layer = self.iface.activeLayer()
        if not layer or QgsWkbTypes.geometryType(layer.wkbType()) != GEOMETRY_POINT or not layer.selectedFeatures():
            QMessageBox.information(self, self.t("stake.selection.required.title"), self.t("stake.selection.required")); return
        geom = layer.selectedFeatures()[0].geometry()
        if geom.isMultipart(): geom = QgsGeometry.fromPointXY(geom.asMultiPoint()[0])
        transform = QgsCoordinateTransform(layer.crs(), self._measurement_crs(), QgsProject.instance())
        geom.transform(transform); p = geom.asPoint(); self.target = QgsPointXY(p)
        self.target_label.setText(self.t("stake.target.value", x=p.x(), y=p.y(), crs=self._measurement_crs().authid()))
        self._update_stake()

    def _activate_helper_pick(self):
        canvas = self.iface.mapCanvas()
        self.map_tool = QgsMapToolEmitPoint(canvas); self.map_tool.canvasClicked.connect(self._helper_picked)
        canvas.setMapTool(self.map_tool); self.helper_label.setText(self.t("stake.helper.set"))

    def _helper_picked(self, point, button):
        canvas_crs = self.iface.mapCanvas().mapSettings().destinationCrs()
        transform = QgsCoordinateTransform(canvas_crs, self._measurement_crs(), QgsProject.instance())
        p = transform.transform(point); self.helper = QgsPointXY(p)
        self.helper_label.setText(self.t("stake.helper.value", x=p.x(), y=p.y(), crs=self._measurement_crs().authid()))
        self.iface.mapCanvas().unsetMapTool(self.map_tool)
        self._update_stake()

    def _update_stake(self):
        self._update_runtime_warnings()
        if self.current_fix is None: return
        fix, rover, _ = self.current_fix
        self.stake_quality_value.setText(self._fix_status(fix))
        self.stake_meta_value.setText(f"{fix.satellites} / {self._number(fix.pdop, 2)}")
        if self.target is None: return
        dx, dy = self.target.x() - rover.x(), self.target.y() - rover.y()
        dist = (dx * dx + dy * dy) ** 0.5
        self.distance_label.setText(f"{dist:.3f} m")
        bearing = (90.0 - __import__("math").degrees(__import__("math").atan2(dy, dx))) % 360
        self.bearing_label.setText(f"{bearing:.1f}°")
        if self.helper is not None:
            ax, ay = self.target.x() - self.helper.x(), self.target.y() - self.helper.y()
            length = (ax * ax + ay * ay) ** 0.5
            if length:
                ux, uy = ax / length, ay / length
                rx, ry = rover.x() - self.helper.x(), rover.y() - self.helper.y()
                along = rx * ux + ry * uy
                cross = ux * ry - uy * rx
                self.station_label.setText(f"{along - length:+.3f} m")
                self.offset_label.setText(f"{-cross:+.3f} m")

    def showEvent(self, event):
        if hasattr(self, "timer") and not self.timer.isActive():
            self.timer.start(500)
        if self.show_position.isChecked() and self.current_fix:
            self._show_fix_on_canvas(self.current_fix[1])
        super().showEvent(event)

    def shutdown(self):
        self.timer.stop()
        if self.serial.isOpen(): self.serial.close()
        if self.position_marker:
            self.position_marker.hide()
            self.position_marker.deleteLater()
            self.position_marker = None

    def closeEvent(self, event):
        if self.position_marker:
            self.position_marker.hide()
        super().closeEvent(event)
