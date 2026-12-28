import sys

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from ams.config import Config
from ams.window import MainWindow


def main():
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    config = Config()
    window = MainWindow(config)
    geometry = config.store.value("geometry")
    if not geometry or not window.restoreGeometry(geometry):
        area = app.primaryScreen().availableGeometry()
        window.resize(min(1440, int(area.width() * 0.95)), min(860, int(area.height() * 0.92)))
    window.show()
    if "--simulate" in sys.argv:
        window.connect_link("simulator")
    elif config.auto_connect:
        window.connect_link("serial")
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
