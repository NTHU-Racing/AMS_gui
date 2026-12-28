import csv
import os

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                             QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                             QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .config import DEFAULTS
from .protocol import CELL_MAX_V, CELL_MIN_V, TEMP_MAX_C
from .theme import MODES


class SettingsDialog(QDialog):
    def __init__(self, config, parent=None):
        super().__init__(parent, Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(440)
        layout = QVBoxLayout(self)

        def group(title):
            box = QGroupBox(title)
            form = QFormLayout(box)
            form.setLabelAlignment(Qt.AlignLeft)
            form.setHorizontalSpacing(12)
            layout.addWidget(box)
            return form

        def number(low, high, step, decimals, suffix):
            s = QDoubleSpinBox()
            s.setRange(low, high)
            s.setSingleStep(step)
            s.setDecimals(decimals)
            s.setSuffix(suffix)
            return s

        form = group("Warning levels")
        self.high = number(CELL_MIN_V, CELL_MAX_V, 0.01, 2, " V")
        self.low = number(CELL_MIN_V, CELL_MAX_V, 0.01, 2, " V")
        self.temp = number(20, TEMP_MAX_C, 0.5, 1, " \u00b0C")
        self.sound = QCheckBox("Play a sound for a new warning or fault")
        form.addRow("Cell voltage above", self.high)
        form.addRow("Cell voltage below", self.low)
        form.addRow("Temperature above", self.temp)
        form.addRow(self.sound)
        note = QLabel("Only on this computer. The AMS shuts down at its own limits:\n%.2f V, %.2f V and %.1f \u00b0C."
                      % (CELL_MAX_V, CELL_MIN_V, TEMP_MAX_C))
        note.setObjectName("dim")
        form.addRow(note)

        form = group("Appearance")
        self.mode = QComboBox()
        for key, name in MODES:
            self.mode.addItem(name, key)
        form.addRow("Color mode", self.mode)

        form = group("Connection")
        self.rate = QComboBox()
        for r in (1.0, 2.0):
            self.rate.addItem("%d per second" % r, r)
        self.auto = QCheckBox("Connect when the program starts")
        form.addRow("Updates", self.rate)
        form.addRow(self.auto)

        form = group("Recording")
        self.record = QCheckBox("Record to CSV while connected")
        self.folder = QLineEdit()
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.folder)
        row.addWidget(browse)
        form.addRow(self.record)
        form.addRow("Folder", row)

        for label in self.findChildren(QLabel):
            if label is not note:
                label.setMinimumWidth(130)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(
            lambda: self._fill({**DEFAULTS, "folder": self.folder.text()}))
        layout.addSpacing(8)
        layout.addWidget(buttons)
        self._fill({k: getattr(config, k) for k in DEFAULTS})

    def _fill(self, v):
        self.high.setValue(v["warn_cell_high"])
        self.low.setValue(v["warn_cell_low"])
        self.temp.setValue(v["warn_temp"])
        self.sound.setChecked(v["sound"])
        self.mode.setCurrentIndex(max(0, self.mode.findData(v["appearance"])))
        self.rate.setCurrentIndex(max(0, self.rate.findData(v["rate"])))
        self.auto.setChecked(v["auto_connect"])
        self.record.setChecked(v["record"])
        self.folder.setText(v["folder"])

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, "Recording folder", self.folder.text())
        if path:
            self.folder.setText(os.path.normpath(path))

    def _accept(self):
        if self.low.value() >= self.high.value():
            QMessageBox.warning(self, "Settings", "The low voltage level must be below the high level.")
        elif not self.folder.text().strip():
            QMessageBox.warning(self, "Settings", "Choose a recording folder.")
        else:
            self.accept()

    def values(self):
        return dict(warn_cell_high=round(self.high.value(), 2), warn_cell_low=round(self.low.value(), 2),
                    warn_temp=round(self.temp.value(), 1), sound=self.sound.isChecked(),
                    appearance=self.mode.currentData(), rate=self.rate.currentData(),
                    auto_connect=self.auto.isChecked(), record=self.record.isChecked(),
                    folder=self.folder.text().strip())


REPORT_HEAD = ("Module", "Voltage (V)", "Highest (V)", "Lowest (V)", "Diff. (mV)", "Lowest cell",
               "Hottest (\u00b0C)", "Sensor")


def report_rows(frame):
    from .protocol import SENSOR_CHANNELS
    rows = []
    for m, volts in enumerate(frame.volts):
        temps = [frame.temps[m][ch] for ch in SENSOR_CHANNELS]
        rows.append((m + 1, "%.2f" % sum(volts), "%.3f" % max(volts), "%.3f" % min(volts),
                     "%.0f" % ((max(volts) - min(volts)) * 1000), volts.index(min(volts)) + 1,
                     "%.1f" % max(temps), temps.index(max(temps)) + 1))
    return sorted(rows, key=lambda r: -float(r[4]))


class ReportDialog(QDialog):
    def __init__(self, frame, when, parent=None):
        super().__init__(parent, Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setWindowTitle("Module report")
        self.resize(740, 480)
        self.rows, self.when = report_rows(frame), when
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Data from %s. Largest voltage difference first." % when.strftime("%Y-%m-%d %H:%M:%S")))
        table = QTableWidget(len(self.rows), len(REPORT_HEAD))
        table.setHorizontalHeaderLabels(REPORT_HEAD)
        table.verticalHeader().hide()
        table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.NoSelection)
        table.setFocusPolicy(Qt.NoFocus)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        for y, row in enumerate(self.rows):
            for x, value in enumerate(row):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignCenter)
                table.setItem(y, x, item)
        layout.addWidget(table)
        save = QPushButton("Export CSV...")
        save.clicked.connect(self._save)
        layout.addWidget(save, alignment=Qt.AlignRight)

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export report", self.when.strftime("AMS_report_%Y%m%d_%H%M%S.csv"), "CSV (*.csv)")
        if path:
            try:
                with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                    csv.writer(fh).writerows([REPORT_HEAD, *self.rows])
            except OSError as e:
                QMessageBox.warning(self, "Export report", str(e))
