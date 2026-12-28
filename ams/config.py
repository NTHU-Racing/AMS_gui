"""Settings that stay on this computer (%APPDATA%/NTHU Racing/AMS GUI.ini)."""
import os

from PyQt5.QtCore import QSettings, QStandardPaths

DEFAULTS = dict(appearance="system", port="auto", last_port="", rate=2.0, auto_connect=False,
                warn_cell_high=4.15, warn_cell_low=3.00, warn_temp=50.0, sound=True,
                record=True, folder="", trend_minutes=5)


class Config:
    def __init__(self, path=None):
        path = path or os.environ.get("AMS_GUI_SETTINGS")
        self.store = (QSettings(path, QSettings.IniFormat) if path else
                      QSettings(QSettings.IniFormat, QSettings.UserScope, "NTHU Racing", "AMS GUI"))
        for key, default in DEFAULTS.items():
            value = self.store.value(key, default)
            try:
                value = str(value).lower() == "true" if isinstance(default, bool) else type(default)(value)
            except (TypeError, ValueError):
                value = default
            setattr(self, key, value)
        if not self.folder:
            self.folder = os.path.normpath(os.path.join(
                QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation), "AMS_GUI"))

    def save(self, **changes):
        for key, value in changes.items():
            setattr(self, key, value)
            self.store.setValue(key, value)
        self.store.sync()
